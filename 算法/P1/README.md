# P1_Planning

此源码包在 Ubuntu 22.04 x86-64 上独立构建。需要 ROS 2 Humble、colcon、CMake、C++17 编译器、ROS 消息生成器、Nav2、TF2、PCL、OpenCV、Eigen3、Boost、glog、JsonCpp 与 PyYAML。私有接口和库的源码随包提供，包级依赖见各 package.xml 与 CMakeLists.txt。

```sh
./build.sh /tmp/build-P1
source /tmp/build-P1/install/setup.bash
ros2 launch p1_planning planning.launch.py map_file:=/绝对路径/路网.json vehicle_spec:=/绝对路径/t100.yaml log_root:=/tmp/v1-logs scene_epoch:=1
```

交付源码根目录的 release.json 及配套 merged install。S 提供地图、T100 车辆尺寸、时钟和传感器输入；本包启动地图服务、全局路径规划、任务调度、局部决策和局部路径规划。运行由 S 提供同一 ROS 域、场景初始状态和控制器。动态冲突预测时域由 local_decision/config/local_decision.yaml 设置，初始值 10 秒。
