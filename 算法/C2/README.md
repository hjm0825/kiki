# C2_Control

此源码包在 Ubuntu 22.04 x86-64 上独立构建。需要 ROS 2 Humble 的 rclpy、ROS 消息生成器、launch_ros、CMake、Python 3.10、colcon 与系统编译器。私有接口和模块健康状态定义随包提供。

```sh
./build.sh /tmp/build-C2
source /tmp/build-C2/install/setup.bash
ros2 launch c2_control control.launch.py task_id:=本次任务 scene_epoch:=1
```

交付源码根目录的 release.json 及配套 merged install。本模块订阅规划轨迹、主车里程计、车辆几何和任务授权，通过 /sim/control_cmd 发布控制指令。TAD Sim 适配器维护车辆模型，按实际车辆运动返回车态。控制参数在 src/c2_control/config/control.yaml，C2 的速度比例增益为 0.65。
