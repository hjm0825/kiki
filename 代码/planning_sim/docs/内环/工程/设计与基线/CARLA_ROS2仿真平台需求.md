# CARLA + ROS2 决策规划仿真平台：需求与搭建方案

> 2026-10-10扩展索引：S0–S8与ET1已按各自记录完成验收。ET2–ET7新增范围见[阶段需求基线](../../阶段/E/Extra-Task-1至7阶段需求基线与决定记录.md)。下文是首期历史方案，其中“后续扩展/非目标”不限制已确认的新阶段，也不表示新功能已经实现；当前能力以实施验收记录为准。

> 2026-09-15：已根据需求讨论形成[详细设计与实施手册](CARLA_ROS2仿真平台详细设计与实施手册.md)。后续实施以该手册为准，尤其是“实际业务 JSON＋平坦物理场地”“RViz2 操作面板及障碍编辑”的更新。本文件保留此前方案内容，供追溯使用。

## 1. 已确认的需求与责任边界

在独立 Ubuntu 主机上，以 CARLA 提供可视化及车辆物理环境，以 ROS2 运行本工程。首期只验证一辆通用阿克曼车辆，使用内置地图中的平坦道路，速度不超过 2 m/s。用 CARLA 真值生成定位、里程计和障碍输入，无需运行感知或定位算法。

| 验证项 | 完成行为 |
| --- | --- |
| A→B | 下发任务，经现有全局规划、决策和局部规划，车辆经过转弯后在 B 点停车 |
| 障碍停车 | 车辆前方存在静态实体障碍，算法响应并使车辆在碰撞前停车 |
| 可观察性 | 同时查看规划轨迹、实际轨迹、目标速度和实际速度；保存运行记录 |
| 可复现性 | 固定地图、车辆、起终点、障碍、参数和版本，可以重新启动同一场景 |
| 工程维护 | 优先新增集中的仿真适配包，内部按模块划分，保留原算法源码 |

用户负责增加轻量轨迹跟踪器，消费现有 `/trajectory_infos`。仿真适配层负责状态输入、工程路网、任务入口和 CARLA 控制执行；跟踪器负责轨迹跟踪、停车判定及控制反馈。双方按第 4 节接口联调。

多车、差速/拖挂底盘、倒车、动态交通、绕障、实车动力学标定、传感器噪声和完整感知链路属于后续扩展。首期保留 CARLA 车辆物理计算，不以逐帧设置位置、强制速度或 Autopilot 代替本工程的控制闭环。

## 2. 硬件与软件基线

| 项目 | 基线或实施要求 |
| --- | --- |
| 主机 | Lenovo ThinkStation P5；Xeon w5-2455X；128 GiB 内存 |
| GPU | 用户确认 NVIDIA RTX A4000（GA104GL）；该型号官方规格为 16 GB 显存，部署时实测确认 |
| 系统 | 现有 Ubuntu 22.04.4 LTS，64 位 |
| 磁盘 | 截图为 4 TB 总容量；部署时确认空闲空间，项目初始建议预留 100 GB 用于安装、构建和有限录包 |
| ROS2 | Humble，采用系统二进制安装，沿用工程已有版本基线 |
| CARLA | 0.9.16，Linux UE4 预编译发布包；服务端与 Python API 严格同版本 |
| Python | Ubuntu 系统 Python 3.10；适配端使用可访问系统 ROS2 包的独立 venv |
| 连接 | 同一主机，Python API 连接本地 CARLA，适配模块通过 ROS2 与算法交换数据 |
| 初始画质 | Low、1280×720、有渲染窗口；一辆车、一个观察视角 |

RTX A4000 的显存规格来自 [NVIDIA 官方资料](https://www.nvidia.com/en-us/products/workstations/rtx-a4000/)。上述配置适合作为首期单车试验的部署基线，但实际帧耗时和资源占用仍需测试。100 GB 是本项目空间预算，不是 CARLA 官方最低要求。

CARLA 0.9.16 提供 Linux 发布包；其官方安装说明覆盖 Ubuntu 22.04，PyPI 提供 Python 3.10 Linux wheel。固定版本安装，避免安装命令隐式选择新版本。[CARLA 发布包](https://github.com/carla-simulator/carla/releases/tag/0.9.16)、[安装说明](https://carla.readthedocs.io/en/0.9.16/start_quickstart/)、[Python wheel](https://pypi.org/project/carla/0.9.16/)。ROS2 Humble 对应 Ubuntu 22.04。[ROS2 支持平台](https://docs.ros.org/en/humble/Releases/Release-Humble-Hawksbill.html)

首期选用 Python API + 本工程适配包，直接取得所需真值并转换为已有消息。因为自定义接口转换无论如何都需要实现，此路径可以集中管理场景、状态和车辆控制。官方 ROS Bridge、CARLA 原生 ROS2 接口暂不加入首期依赖；需要增加标准传感器链路时再评估。无需为本阶段编译 Unreal Engine、运行容器、安装 CUDA Toolkit 或引入其他自动驾驶软件栈。上述是项目实施取舍，不是对 CARLA 功能的限制。

## 3. 模块与真实数据流

首期新增一个 `carla_sim_adapter` ROS2 包，内部按下表分模块。模块应有独立启动/调试入口；连接、坐标转换、配置解析等代码共享。轨迹跟踪器可由用户作为独立 ROS2 包提供。

| 模块 | 职责与输出 |
| --- | --- |
| 公共运行模块 | 唯一 CARLA 步进者；创建场景；发布时钟及统一状态；执行控制命令；场景清理 |
| 全局规划适配 | 从所选道路准备工程路网文件；调用既有任务 Action；观察全局规划结果 |
| 局部规划输入适配 | 生成 TF、里程计、定位状态、底盘状态、占据栅格及实际使用的辅助输入 |
| 控制执行接口 | 接收用户跟踪器的控制输出，校验时效、限幅后交给公共运行模块执行 |
| 记录与显示 | 规划/实际轨迹显示、关键消息录制、误差和停车结果统计 |

```mermaid
flowchart TD
    Map[场景路网准备] --> MS[route_map_server]
    MS --> GP[route_planner]
    Task[任务入口] --> MB[move_base：内嵌 decider]
    GP -->|全局路径| MB
    MB -->|PlanningInput / DeciderOutput| LP[local_path_planner]
    LP -->|PlanningResult| MB
    LP -->|TrajectoryInfos| TC[用户提供的轨迹跟踪器]
    TC -->|控制命令| Adapter[控制执行接口]
    Adapter --> CARLA[CARLA 物理车辆]
    CARLA --> State[真值输入适配]
    State -->|TF / 里程计 / 路网相关状态| MB
    State -->|定位状态 / 底盘 / 障碍| LP
    State -->|车辆位姿和速度| TC
    TC -->|ControlFeedback| LP
    LP --> View[轨迹显示与记录]
    State --> View
```

`decider` 在当前工程中构建为库，不能在启动清单中虚构一个独立决策节点。`route_map_server` 读取的是本工程路网格式，CARLA 地图需要经过路网准备才能供现有全局规划使用。

## 4. 接口约定与接入陷阱

### 4.1 已有接口

| 接口 | 类型 | 仿真侧处理 |
| --- | --- | --- |
| `/move_base_action` | `move_base_msgs/action/MoveBase` | 通过 Action 发送路网任务，首期使用 `actiontype=10`；根据实际路网填写 start/goal |
| `/callroutemap` | `route_map_srvs/srv/GetRouteMap` | 保留原地图服务，返回仿真场景对应的工程路网 |
| `/json_route_map` | `sta_nav_msgs/msg/GeometryGraph` | 保留原地图服务发布，核对节点、边和属性 |
| `/callroutepath` | `sta_nav_srvs/srv/GetRoutePath` | 调用真实全局规划，不能以预制完整路径冒充结果 |
| `/chassis/odom` | `nav_msgs/msg/Odometry` | 发布仿真车速和位姿；`twist.linear.x` 是车体纵向有符号速度，单位 m/s |
| TF | `map → odom → base_link` | 本阶段 map→odom 可为静态单位变换；odom→base_link 来自仿真真值，单一发布者 |
| `/pose` | `location_msgs/msg/Location` | 填入真值位姿；当前局部规划将 `x_dev` 作为定位状态读取，正常值为 0 |
| `/chassis_info` | `vcu_msgs/msg/ChassisInfo` | 按消息定义：`real_speed` 为 km/h，`real_angle` 为度、右转为正；转弯联调检查源码符号一致性 |
| `/occupancy_grid` | `nav_msgs/msg/OccupancyGrid` | 发布 base_link 局部栅格；占据值100、自由值0；大小、分辨率、原点与数据一致 |
| `/segmented_cloud_pure` | `sensor_msgs/msg/PointCloud2` | 从同一障碍真值采样生成 base_link 点云，供全局/局部规划使用；仿真覆盖激光外参 x/y/z/yaw 为0 |
| `/local_planner/planning_input` | `ld_decider_msgs/msg/PlanningInput` | 保留 move_base→局部规划链路 |
| `/local_planner/decider_output` | `ld_decider_msgs/msg/DeciderOutput` | 保留 move_base→局部规划链路 |
| `/local_planner/planning_result` | `ld_decider_msgs/msg/PlanningResult` | 保留局部规划→move_base反馈 |
| `/trajectory_infos` | `ld_planning_msgs/msg/TrajectoryInfos` | 用户跟踪器输入；外层 header 的 frame 为 map |
| `/control_feedback` | `ld_control_feedback_msgs/msg/ControlFeedback` | 用户跟踪器输出；实际到点后反馈 `ARRIVE_DEST=2`，取消反馈 `TASK_CANCELED=9` |

Action Result 字段在当前消息中拼写为 `finsh`，实现时应按原定义使用。

最容易影响跑通的约定：

1. **位置依赖 TF。** `/pose` 的当前回调主要读取 `x_dev` 状态，不能用“已经发布 /pose”代替 TF 验收。该字段的消息注释与消费语义不同，仿真适配应明确记录这一兼容约定。
2. **轨迹末点不等于任务终点。** 当前局部规划存在终点后的 8 m 延长段，跟踪器应读取 `destination_info.position` 和停车命令，以目标位置与实测车速判断到点。
3. **零速轨迹和急停都必须生效。** 跟踪器处理 `estop_command`、零速轨迹、空轨迹和输入过期，不得继续沿用旧油门。
4. **底盘枚举跨接口不同。** 局部规划参数 `vehicle.chassis_type=20` 表示阿克曼；轨迹消息应使用 `ChassisType.ACKERMAN` 常量，不能直接把参数值 20 填入消息枚举。
5. **尺寸参数按源码名称覆盖。** 当前有效参数是 `vehicle.vehicle_width`、`vehicle.vehicle_length`、`vehicle.wheel_base`、`vehicle.base_link2back`。原 vehicle.yaml 中的 `vehicle.chassis_width/length` 与源码读取名不一致，仿真配置使用有效名称。
6. **路网也有车辆约束。** 同时检查全局规划的 `move_base.vehicle.chassis_type`、路网边的 chassistype、方向、速度和转弯半径。首期每段 `curve.limit.control_type=0`（AUTO_PURSUIT），并将 move_base 的 `route_map_server.edge.control_type` 默认值从3覆盖为0；当前代码对其他已知控制类型会中止任务，不能直接沿用默认配置。
7. **障碍栅格需要周期更新。** 代码对过期栅格有降速/停车逻辑；首期发布 10 Hz，初始空场景也发布真实空栅格。当前转换逻辑识别值 100 为障碍，不能只发布数值 1。
8. **状态辅助消息按消费条件接入。** 核对 `/locate_type`、`/chassis/state`、`/up_control_stop`、`/up_control_stop_all`、`/trouble/diagnose` 等的初始化和触发条件。只对缺失的外部设备提供有来源说明的正常状态；碰撞、失联和实际算法故障必须保留。

原始依据：[任务入口](../../../../ws/src/move_base/src/move_base.cpp)、[局部规划与回调](../../../../ws/src/local_path_planner/local_path_planner/src/local_path_planner.cpp)、[车辆消息](../../../../ws/src/messages/vcu_msgs/msg/ChassisInfo.msg)、[轨迹消息](../../../../ws/src/messages/ld_planning_msgs/msg/TrajectoryInfos.msg)、[到点信息](../../../../ws/src/messages/ld_planning_msgs/msg/DestinationInfo.msg)、[反馈消息](../../../../ws/src/messages/ld_control_feedback_msgs/msg/ControlFeedback.msg)。

### 4.2 用户轨迹跟踪器的交付接口

输入为 `/trajectory_infos`、车辆 TF 和 `/chassis/odom`。跟踪器使用轨迹位置与目标速度生成控制，解释行驶方向、停车和急停字段；对当前发布函数未赋有效值的可选字段，不应假设已经有可用的前馈量。

建议跟踪器输出三个明确命名的标量字段 `throttle`、`brake`、`steer`，范围分别为 [0,1]、[0,1]、[-1,1]，控制执行接口调用 CARLA `VehicleControl`。首期前进驾驶，挡位由场景配置固定。ROS2 传输消息优先复用用户跟踪器已有定义；没有合适定义时才在适配包增加一个带 Header 的小消息，避免用含义不明的数组占位。[CARLA 车辆控制接口](https://carla.readthedocs.io/en/0.9.16/python_api/#carlavehiclecontrol)

建议初始控制更新 20 Hz、控制命令过期门槛 0.5 s；这些属于可调初值，必须与实测规划周期一起确认。跟踪器只有在位置、朝向、实测速度均满足停车条件后，才反馈 ARRIVE_DEST；普通障碍停车不能误报为到达目标。每次新任务重置完成状态，避免上一任务的反馈污染下一任务。

### 4.3 坐标、车辆参考点与障碍真值

对首期平坦场景，CARLA 世界坐标转换到 ROS map 的基础映射为 x 不变、y 取负、z 不变，平面 yaw 取负。若增加地图原点偏移，路网、障碍、车辆、目标和轨迹显示必须使用同一个变换。完整三维姿态按旋转矩阵换基，不用平面规则处理所有欧拉角。

`base_link` 的位置必须对应规划/跟踪器采用的车辆参考点，建议首期统一为后轴中心；CARLA actor 原点与该点不一定重合，应用固定外参修正。轴距、车宽、车长和车尾距离依据所选模型测定。CARLA 速度向量先变换到相同参考点与车体坐标，再填入 odom，不能把世界 x 速度当成前进速度。

转角先做静止左转、右转及低速圆弧检查：确认 CARLA 转向、ROS yaw、ChassisInfo 注释及原算法消费符号一致。当前源码的转角预测使用方式与“右转为正”的消息注释存在需实测核对的地方，不通过反复取负掩盖冲突。

首期从场景中的障碍物包围盒生成占据栅格，排除本车。障碍先统一到 map，再按同一帧车辆位姿转换到 base_link；当前碰撞路径使用车体局部坐标，必须发布 base_link 局部栅格，不能仅修改 frame_id。固定局部窗口尺寸，每次从真值重新栅格化，分辨率先沿用工程 0.05 m。窗口前向范围覆盖停车距离与预测轮廓，后向覆盖车尾；具体尺寸随模型确定。

栅格 origin 姿态设单位四元数，Y方向保持居中，即 origin.y=-height×resolution/2，采用偶数行数；当前 `XY2map` 按 `height/2+y/resolution` 索引Y，不能任意设置Y偏移。X方向按 origin.x 索引。检查前方、左侧、右侧三个已知障碍的栅格位置，再进入闭环。栅格描述的障碍必须在 CARLA 中有碰撞实体；道路外不可通行区域也应一致表达。检查算法自身安全余量，避免重复膨胀导致整条道路不可走。

同一障碍几何同时生成 `/segmented_cloud_pure` 所需的 XYZ 点云，建议初始10 Hz。该接口由全局和局部规划共同订阅；局部回调按配置外参转换点，而非自动按 frame_id 变换，因此仿真发布 base_link 点云时将激光外参 x/y/z/yaw 全部覆盖为0。空场景可发空点云，有障碍场景必须与栅格一致；采样密度要满足代码中的障碍点数阈值，避免只发少量顶点而未触发检测。这是几何真值转换，无需运行激光传感器或感知算法。

CARLA 原始坐标及 actor 状态接口见 [Python API](https://carla.readthedocs.io/en/0.9.16/python_api/)。

### 4.4 仿真时间与调度

公共运行模块是唯一 `world.tick()` 调用者，也是唯一 `/clock` 发布者。初始采用同步模式、固定步长 0.05 s；物理子步保持 0.01 s、最多 10 步。所有状态消息从同一帧快照取值，以该帧仿真时间盖戳。启用仿真时间的 ROS2 节点统一设置 `use_sim_time=true`。[CARLA 同步与步长](https://carla.readthedocs.io/en/0.9.16/adv_synchrony_timestep/)

本工程仍存在墙钟调度：例如 move_base 等待局部规划结果的 500 ms 超时。设置 use_sim_time 不会自动改变这类等待。首期把仿真节拍限制为接近实时运行，逐帧应用最新有效控制、推进物理、发布状态，并允许 ROS2 回调在独立执行器处理；不无限加速 tick，不以等待新轨迹的阻塞调用卡住状态发布。控制无效则执行制动并记录原因。

首期不承诺暂停、单步和加速运行时所有超时逻辑正确，也不承诺 ROS2 调度逐帧确定性。每次场景重置重启任务相关节点和跟踪器，清理旧轨迹/反馈及 TF 缓存；固定场景配置后比较多次运行结果。

## 5. 分阶段搭建与验收

### M0：主机环境与 CARLA 运行

在专用 Ubuntu 主机记录 `nvidia-smi`、`python3 --version`、`df -h`、系统版本和当前 ROS2 环境。驱动应能正确识别 A4000，并能运行 CARLA 图形窗口。保留现有可用驱动；若窗口启动异常，先核对渲染错误、显卡选择和桌面会话。

安装 ROS2 Humble，按[官方安装入口](https://docs.ros.org/en/humble/Installation.html)完成软件源和环境设置。准备编译工具、colcon、rosdep、Python venv。建议目录：

```text
~/planning_sim/
  vendor/carla-0.9.16/       CARLA 发布包
  source_snapshot/         本次工程原始副本
  ws/src/                  独立构建副本 + 后续适配包 + 用户跟踪器
  venv/                    适配端 Python 环境
  runs/                    场景参数、指标、rosbag2
```

从第 2 节发布页下载 Linux 0.9.16 包，解压至专用目录。记录下载来源和本地 SHA256，先使用随包地图。完成 ROS2 安装后，准备 Python 环境：

```bash
source /opt/ros/humble/setup.bash
python3 -m venv --system-site-packages ~/planning_sim/venv
source ~/planning_sim/venv/bin/activate
python -m pip install 'carla==0.9.16'
python -c 'import carla, rclpy; print("CARLA / ROS2 imports OK")'
```

在一个终端启动服务端：

```bash
cd ~/planning_sim/vendor/carla-0.9.16
./CarlaUE4.sh -quality-level=Low -windowed -ResX=1280 -ResY=720 -nosound
```

另一个终端激活上述环境，再验证连接和版本：

```bash
python - <<'PY'
import carla
client = carla.Client('127.0.0.1', 2000)
client.set_timeout(10.0)
print('client:', client.get_client_version())
print('server:', client.get_server_version())
print('map:', client.get_world().get_map().name)
print('available maps:', client.get_available_maps())
PY
```

Low 画质和窗口参数依据[渲染选项](https://carla.readthedocs.io/en/0.9.16/adv_rendering_options/)。验收：窗口正常、客户端/服务端为同一版本、可以查询地图；记录空场景 GPU/内存占用。此阶段完成后再接算法。

### M1：原工程构建闭合

把源代码复制到 `source_snapshot`，再准备独立 `ws/src` 构建副本，保留原目录层级。当前多数消息目录采用 ROS1/ROS2 双模板，先只准备 ROS2 构建文件，原始目录不改。以下示例只在独立构建副本中运行：

```bash
cd ~/planning_sim/ws
for pkg in src/messages/*; do
  [ -d "$pkg" ] || continue
  if [ ! -f "$pkg/package.xml" ] && [ -f "$pkg/package/package_ros2.xml" ]; then
    cp "$pkg/package/package_ros2.xml" "$pkg/package.xml"
  fi
  if [ ! -f "$pkg/CMakeLists.txt" ] && [ -f "$pkg/cmake/CMakeLists_ros2.txt" ]; then
    cp "$pkg/cmake/CMakeLists_ros2.txt" "$pkg/CMakeLists.txt"
  fi
done
colcon list
```

不直接批量运行各包 make.sh：其后续还包括系统安装或 deb 打包步骤。新增 geo_lib 已有根级构建文件，其主要依赖为 Eigen3、Boost(system)。

先核对 colcon 识别结果及主链路的递归依赖。把无关消息包排除出首期构建/依赖安装清单，只准备实际需要的包。当前已知 `ld_planning_msgs/package.xml` 声明 `vehicle_msgs`，而本目录无该包，静态检查暂未发现实际引用：在构建副本中再次核对消息、CMake 和导出依赖；确认是陈旧声明后移除该构建声明并保存补丁，否则补齐实际依赖。不能只跳过 rosdep 错误后宣称依赖完整。

对已确认的依赖集合运行 rosdep，补充 CMake 实际需要而 package.xml 未完整声明的系统库；涉及 Nav2、PCL、OpenCV、glog、Boost、Eigen 等。还需核对工作区包声明：当前 move_base 的 CMake 使用 `move_base_msgs`、`sta_common_msgs`，其 package.xml 未完整声明，应在构建副本补齐；否则 `--packages-up-to` 可能漏选依赖。元数据修正完成后首次构建主链路：

```bash
source /opt/ros/humble/setup.bash
cd ~/planning_sim/ws
colcon build --symlink-install --packages-up-to \
  route_map_server route_planner move_base local_path_planner \
  --cmake-args -DCMAKE_BUILD_TYPE=RelWithDebInfo
source install/setup.bash
ros2 pkg executables route_planner
ros2 pkg executables move_base
ros2 pkg executables local_path_planner
```

验收：主链路包及依赖全部编译完成，可导入自定义消息，可加载 geo_lib。生成构建记录和最小补丁清单。编译失败先归类为环境/元数据/源码兼容问题，避免通过大规模改算法来解决接入问题。

### M2：场景与真值输入适配

实现公共运行模块和局部输入适配；选择实际随包可用的一张地图、一辆内置四轮阿克曼车辆、一段含宽缓转弯的道路，保存地图名称、蓝图 ID、起终点和固定种子。车辆限速先从 1 m/s 开始，最高 2 m/s。

启动 CARLA、仿真步进和输入适配，暂不下发导航任务。验证 TF、速度、底盘和栅格。用短时控制命令检查直行、左右转、制动及角度符号；结束后重置场景。命令示例：

```bash
ros2 topic hz /chassis/odom
ros2 topic hz /occupancy_grid
ros2 topic echo /pose --once
ros2 run tf2_ros tf2_echo map base_link --ros-args -p use_sim_time:=true
ros2 topic info /chassis/odom --verbose
```

验收：数据与 CARLA 画面一致；所有 TF 同源且可查询；QoS 匹配已有订阅器；不存在帧混用、速度单位错误和镜像转向。输入未就绪时不启动任务。

### M3：工程路网与全局规划联调

全局适配模块沿所选 CARLA 道路准备一个小型工程路网，包含起点、转弯连接和终点。以 `route_map_server/test` 中样例及解析器为格式依据，核对节点 ID、边连通性、方向、阿克曼可行转弯半径和速度约束；每段控制类型设为0，并检查生成的 RoutePath 保留该值。保存 CARLA 坐标到工程 map 的映射。

保留现有地图服务，按其约定放置 `/opt/leador/maps/<仿真地图名>/shapefile/map.json` 和 last_map 文件。部署前检查同名目录，使用独立仿真名称；只为所需目录配置当前运行用户的权限。工程还使用 `/opt/leador/logs`、`/opt/leador/data/control` 等路径，启动前准备这些目录。

启动地图服务与全局规划，检查 `/callroutemap`、`/json_route_map` 和 `/callroutepath`。首期起终点放在路网上，使用路网任务，避免依赖尚未提供的 `/callfreepath`。若真实调用路径仍请求该服务，应定位触发条件并补齐实现/配置；不得伪造服务成功或直接返回直线掩盖缺口。

验收：现有全局规划输出包含预期转弯，路径在 CARLA 道路内且方向正确；更换合法目标时结果相应改变。单独播放预制全局路径只可用于定位接口问题。

### M4：决策和局部规划数据流贯通

由适配包统一启动原节点，加载原参数后叠加仿真参数。明确 `debug_enable_1=0`、`debug_enable_2=0`、`just_for_plan=false`，并覆盖阿克曼参数、尺寸、速度和时间配置。当前 local_path_planner 原 launch 未暴露通用仿真参数文件入口，新的统一 launch 可直接启动其原 executable 并传入覆盖项，无需改原源码。

通过 `/move_base_action` 下发 A→B 任务。观察真实 `/callroutepath` 请求、PlanningInput、DeciderOutput、PlanningResult 和 TrajectoryInfos 的顺序及状态。所有节点 ready 后才发任务。

验收：轨迹持续输出、位于正确 map 坐标内、方向与速度有效；局部规划结果能回到 move_base；任何零速结果可通过诊断状态解释。此阶段尚不能判定车辆物理闭环完成。

### M5：接入用户跟踪器，完成 A→B

按第 4.2 节接入跟踪器和控制执行接口。从原算法产生的轨迹驱动车辆，展示规划路径与实际轨迹。使用独立于 ARRIVE_DEST 消息的真值评估，验证车辆确实在任务目标停车。

验收：车辆通过转弯到达目标，实际速度降为零附近；跟踪器反馈到点，局部规划和 move_base 完成任务；全程无位置瞬移、Autopilot 接管或碰撞。实际驾驶过程中不调用强制位姿/速度 API；场景初始化和重置单独记录。

### M6：障碍停车、记录和交付

重置同一场景，在道路前方放置静态碰撞实体，并把同一实体的占据范围输入局部规划。障碍出现距离应大于当前速度下的制动距离、链路延迟行驶距离和车辆安全余量之和，避免把物理上无法停止的场景作为首个验收用例。

验收：障碍进入有效输入后能观察到算法停车决策/零速轨迹，随后产生制动、实际停车；车辆未接触障碍，且没有误报到达终点。记录完整因果链时间戳。

两种场景分别重置后运行 3 次。交付统一启动入口、两份场景配置、版本清单、构建补丁、轨迹记录和验收结果；停止时只销毁本次创建的 actors，并恢复本次修改的仿真设置。

#### M6/S8 补充交付要求（2026-09-24 确认）

1. **零参数一键启动。** 客户从关闭状态只执行工程根目录的
   `./start_simulation.sh`，脚本自行启动或复用 CARLA，加载固定业务场地，启动
   真实算法链、控制器、场景管理和 RViz2。客户不需要手工 `source` 环境、导出
   参数或分别打开多个 launch；`./stop_simulation.sh` 只停止本次入口管理的进程。
2. **运行日志与研发证据分离。** 客户每次一键启动产生独立的
   `log/startup-YYYYmmdd-HHMMSS/`，至少包含总启动日志、CARLA 服务端日志（由
   本次脚本启动时）、场地加载报告、ROS2 日志和算法 glog。`runs/` 只保存研发、
   调试和阶段验收证据；工作区构建日志保留在 `ws/log/`。历史 `runs/` 证据不要求
   迁移。基础会话日志路径切换已经完成，不能把它误写成逐任务数据录制已完成。
3. **任务启动状态必须可见。** 点击“开始任务”后，界面至少区分“任务已受理、
   全局规划中、等待首帧局部轨迹、控制器已接管、车辆运行中、已到达目标、失败、
   已取消”，并显示当前阶段已等待时间。车辆尚未起步时不能只显示含义模糊的
   `RUNNING`，以免用户把正常规划/接管延迟误判为没有执行。
4. **规划显示语义固定。** 业务路网显示使用与规划器一致的稠密曲线几何，不把
   贝塞尔控制点直接连成粗折线；边界线可不显示，但所有真实可规划中心线必须
   完整显示。全局规划路径使用蓝色，滚动局部路径使用粉色，实际轨迹使用绿色；
   局部路径允许因滚动时域、平滑和避障与全局路径不逐点重合，但应持续刷新并
   保持在有效全局路径走廊内，停止刷新必须给出原因。
5. **逐任务记录在 S8 最后实施。** 每次任务最终应按 `task_id` 独立保存任务请求、
   全局路径、局部路径时间序列、实际轨迹、执行控制、状态事件和结果摘要，并能
   关联所属 `startup-*` 会话。该项在完成当前功能与交互收尾后实施；在记录器完成
   前，不得宣称现有普通文本日志可以完整重建轨迹。

## 6. 验收指标与记录要求

以下量化数值为本方案的首期初值，不代表实车精度承诺；M5 前依据所选模型和用户跟踪器能力固定到场景配置，验收后不能为通过结果临时放宽。

| 指标 | 初始判据 |
| --- | --- |
| 运行场景 | 单车、平坦道路、速度≤2 m/s，两种场景各连续成功 3 次 |
| 到点 | 后轴参考点距目标≤0.3 m、航向误差≤10°、速度绝对值≤0.05 m/s并持续1 s；与工程原停车门槛取更严格者 |
| 跟踪误差 | 记录相对有效行驶轨迹的横向误差均值、P95和最大值；初始以最大值≤0.5 m作为检查门槛，转弯失败需区分路径不可行和控制误差 |
| 障碍停车 | 无碰撞；车体轮廓到障碍边界的净距≥0.5 m，且满足配置要求的更大停车间距；无需 ARRIVE_DEST |
| 时效 | 里程计/TF初始20 Hz，栅格10 Hz；记录实际发布频率、消息年龄和规划/控制延迟，无持续输入过期 |
| 性能 | 记录实时因子=仿真经过时间/墙钟经过时间、帧耗时P95、CPU/RAM/显存峰值；首期争取接近1，不以画面FPS替代物理步频 |
| 故障可见 | 空轨迹、过期控制和连接中断均有明确记录，不沿用失效控制 |

RViz2 是客户任务操作与路网/全局路径/局部路径/实际轨迹显示界面；CARLA 窗口用于
观察物理车辆和场景。轨迹绘制限频、限制历史长度。首次性能测量运行完整闭环至少
10 分钟；资源不足时先减少显示与绘制负载，保持已验证的物理步长和控制节拍。

S8 最终录包清单至少包含：`/clock`、`/tf`、`/tf_static`、`/chassis/odom`、`/pose`、`/chassis_info`、`/occupancy_grid`、`/segmented_cloud_pure`、三条局部规划交互消息、`/trajectory_infos`、`/control_feedback`、跟踪器实际控制输出及独立实际轨迹。任务请求和结果由任务入口另存结构化记录。静态 TF 录制需检查 transient-local QoS，回放不应依赖现场节点补发。逐任务录制属于上述 M6/S8 最后实施项，基础会话日志落盘不等于已经满足本条。

每次运行保存地图/车辆/障碍参数、ROS参数、代码版本或文件摘要、CARLA版本、GPU驱动、场景结果及异常原因。rosbag2 回放用于观察消息和定位问题；CARLA recorder 可按需要另存物理场景记录，不能把消息回放等同于重新执行算法闭环。

## 7. 当前待实施清单

- [ ] 专用主机驱动、空闲空间及 CARLA 窗口冒烟通过。
- [ ] 在独立构建副本准备消息模板，解决 vehicle_msgs 声明，编译主链路及 geo_lib。
- [ ] 实现一个模块化适配包：统一运行、全局适配、局部输入、控制执行和记录。
- [ ] 用户提供轨迹跟踪器，并实现停车/急停/过期输入处理与到点反馈。
- [ ] 完成场景路网转换、尺寸配置和转向符号核对。
- [ ] 完成 M4 数据流贯通、M5 A→B、M6 障碍停车及重复运行记录。

截至本文写入，以上均未在专用主机验证。优先顺序为 M0→M1→M2→M3→M4→M5→M6，每阶段通过后再扩展下一阶段。
