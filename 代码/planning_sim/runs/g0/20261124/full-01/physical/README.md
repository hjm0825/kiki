# ET9-B01 整车仿真复验边界

**固定 GP 6e37572 的 ET9-B01 本轮未运行到任务。** 已核实地图、私有显示、隔离域、固定制品与活动安装的身份。在隔离前检中，原启动器依赖的 ROS Python 环境初始化失败，因此未进入 CARLA 地图事务、LoadScene、StartTask 或控制写入。当前车辆是否自然到达和是否停稳均未观测。

| 前提 | 本轮取得的事实 |
| --- | --- |
| 地图、XODR 和场景 | A 的活动指针与 ET9-B01 都指向 bb4ef84e…；重新计算 effective、XODR、config、geometry、source 文件 SHA。原场景后轴点约 (382.9935,−228.3285)，目标 (342.9937,−228.4684)，无静态/动态对象。详见[地图身份](closure.json)与[场景和旧包核验](historical-bags.json)。 |
| 启停与控制 | 原启动器固定 ROS_DOMAIN_ID=173，默认 RPC 2000，检测到可连 CARLA 会复用并加载地图；停机脚本按会话身份收回控制。原路径不能用另一个 ROS 域号覆盖，因此前检使用独立网络、PID、IPC、/tmp、/run、HOME、虚拟设备。两个同名域在网络层隔离。A 自身在前检时不持有仿真会话，[初次检查](../inventory/physical-preflight.json) 记录了活动桌面，保留原会话状态与地图指针。 |
| 窗口与 GPU | 新命名空间无宿主 GPU 或 X socket，系统 SDL 的 dummy 后端不能建立 Vulkan 窗口。私有 GNOME headless 的软件渲染器已建立，随后私有 D-Bus/AppArmor 查询在只读环境失败。另从现有 Ubuntu 包索引固定版本下载 865984 字节的 Xvfb，核 SHA 后单独解包；使用全新私有 Xauthority 和专用 :71，实际建成 SDL Vulkan 窗口，宿主桌面和 GPU 完全隔离。此步仅检查显示先决条件。[首次检查](isolated.json) · [GNOME 结果](private-compositor.json) · [Xvfb 结果](x-private-01/preflight.json) |
| 启动器实际 GP | 宿主 source 原入口使用的两个 setup 后为 ROS 2 Humble，route_planner 解析到 A 安装、CARLA 与 rclpy 可导入。活动 GP 的 SHA 为 134874c0…，固定提交本轮新 ON 为 fbde079c…，该运行环境 ldd 缺 libld_logger_msgs__rosidl_typesupport_cpp.so。库和服务测试用私有配套依赖。物理前检把固定新 ON 只读挂到命名空间内同一入口；宿主活动 ELF 前后 SHA 相同。[宿主实际环境](host-environment.json) · [映射参数及指纹](x-private-01/launcher.json) |
| 原启动器所需 Python ROS | 在私有 X 正常的同一隔离域中，source /opt/ros/humble/setup.bash 的 _local_setup_util.py 读取被拒。这个步骤返回 2，后续的包解析和 ldd 在该命名空间没有执行。另一次真实服务测试分别尝试原 rclpy、暂存快照与另一隔离入口，三次均在导入处报 EACCES。原整车启动需 Python ROS launch、运行时、地图主管与场景主管。仅网络命名空间且不重映射用户身份的探测返回 EPERM。原生服务客户端已覆盖的部分记录在服务套件。[隔离 setup 原错误](x-private-01/isolated-ros.log) · [原 rclpy](../service/off-01/driver.log) · [快照](../service/off-02/driver.log) · [另一隔离入口](../service/off-03/driver.log) |
 
**旧整车证据。** 本轮以 SQLite URI 模式 ro、immutable 直接读取 3 个原始录包，重新计算 SHA、quick_check 并逐话题与 metadata 比较。11 月 6 日自然任务为 SUCCEEDED（22685 条），起步取消为 CANCELED（2064 条）；11 月 9 日地图服务 M3 自然任务为 SUCCEEDED（22803 条）。三包 quick_check 都为 ok，话题计数及总数一致。9 日的 GP 子库为 055796d，工作区当时还有未提交候选；6 日也属于此前 D1 阶段。终态来自各次原行动结果记录。本轮没有重放旧任务为当前算法产出。[逐话题/文件核验](historical-bags.json) · [M3 原源码身份](../../../../extra-task-9/20261109/rms-runtime-01/runtime-source.json)

**复用条件。** 原业务入口保持零参数；环境恢复后应先在隔离域中核实原 setup、rclpy、ros2 launch、A 的 adapter 与固定 GP 配套依赖，随后才具备运行任务的条件。前检可通过本目录 namespace.py 的 preflight 参数、一个新的本目录回执名、经核验的临时 Xvfb 程序路径重跑。它读取本批部署记录，在私有命名空间只读映射固定 ELF，以全新的临时目录承接启动器的日志和状态路径。原始运行证据保留在原位。
