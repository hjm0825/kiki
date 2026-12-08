#!/usr/bin/env bash
set -eo pipefail
source /opt/ros/humble/setup.bash
cd /home/leador/planning_sim/ws
source install/local_setup.bash
export CMAKE_BUILD_PARALLEL_LEVEL=4
colcon build --symlink-install --parallel-workers 3 --cmake-force-configure --allow-overriding communication_msgs --cmake-args -DBUILD_TESTING=ON
