# Planning Simulation

CARLA 0.9.16 + ROS 2 Humble. Simulation modules live under `ws/src/` as ordinary files. No Git submodules or company GitLab checkout are required.

## Start

1. Prepare Ubuntu 22.04 (x86_64), Python 3.10 with venv, ROS 2 Humble, colcon, CMake, a C++ compiler, and working graphics drivers. This primarily targets a graphical desktop with RViz2.
2. Put the matching Linux archive at `packages/CARLA_0.9.16.tar.gz`. The restore script verifies its size and SHA-256.
3. Run `./setup_simulation.sh` from this clone. To only compile and check the installation, use `./setup_simulation.sh --restore-only`. After successful restore you can start with `./start_simulation.sh`; stop with Ctrl+C or `./stop_simulation.sh`.

A healthy launch shows all five flags true in ROS 2 `/sim/status`: CARLA connected, truth ready, map ready, algorithms ready, and tracker ready. The default startup loads the bundled test map without replaying historical scenarios. CARLA, prior runs and local settings are not committed.

`ws/src/parking_planner` is retained for reference and uses ROS 1/catkin. It is deliberately excluded from the ROS 2 simulation build; the supplied B01 smoke test uses the ROS 2 stack.
