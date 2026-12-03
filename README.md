# Planning Simulation

CARLA 0.9.16 + ROS 2 Humble. Simulation modules live under `ws/src/` as ordinary files. No Git submodules or company GitLab checkout are required.

## Start

1. Use a host configured to read the repository’s protected source files. Prepare Ubuntu 22.04 (x86_64), Python 3.10 with venv, NumPy, Pillow and PyYAML (Ubuntu packages `python3-numpy python3-pil python3-yaml`), ROS 2 Humble, colcon, CMake, a C++ compiler and working graphics drivers. The normal entry point opens the system browser on a graphical desktop.
2. Put the matching Linux archive at `packages/CARLA_0.9.16.tar.gz`. The restore script verifies its size and SHA-256.
3. Run `./setup_simulation.sh` from this clone. To only compile and check the installation, use `./setup_simulation.sh --restore-only`. After successful restore you can start with `./start_simulation.sh`; stop with Ctrl+C or `./stop_simulation.sh`.

在已准备好的本机运行 `./start_simulation.sh`，默认浏览器会打开 [仿真工作台](http://127.0.0.1:8765/)。脚本同时启动离屏 CARLA 和 ROS 2。地图库中选择「园区单向环道」，在示意主图点车形键摆放 T100、点旗形键设置终点，再点「开始」。下次启动会恢复上次从地图库成功打开的场地与初始布置。使用 `./stop_simulation.sh` 或在启动终端按 Ctrl+C 退出。[相对基线的变更与复验方法](docs/第一阶段基线变更.md) · [第一阶段验收台账](docs/第一阶段验收台账.md)

The launcher starts CARLA with GPU off-screen rendering and opens the workbench at `http://127.0.0.1:8765/`. The session URL is also printed and recorded in the startup log directory in `web-url`. The default ego is the company T100 four-wheel tractor. Project control commands drive a low-speed kinematic bicycle model, and the workbench renders its STEP body against the live CARLA RGB and depth frames. Set `PLANNING_SIM_VEHICLE=tesla` for the native Model 3, `PLANNING_SIM_RVIZ=true` for the diagnostic RViz display or `PLANNING_SIM_RECORDING=true` for the existing recorder. Ordinary web trials run with the recorder disabled.

A healthy launch shows all five flags true in ROS 2 `/sim/status`: CARLA connected, truth ready, map ready, algorithms ready, and tracker ready. The launcher loads the active map. To run the reference loop, open the six-node one-way ring in 地图库, place the tractor on the north straight facing east, set a goal behind it on that straight, and click 开始. CARLA, prior runs and local settings are not committed.

`ws/src/parking_planner` is retained for reference and uses ROS 1/catkin. It is deliberately excluded from the ROS 2 simulation build; the supplied B01 smoke test uses the ROS 2 stack.
