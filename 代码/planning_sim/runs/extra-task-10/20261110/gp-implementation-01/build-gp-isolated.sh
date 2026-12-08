#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "$script_dir/../../../.." && pwd)"
output="${1:-$script_dir/isolated}"
mkdir -p -- "$output"
output="$(cd -- "$output" && pwd)"
exec env -u AMENT_PREFIX_PATH -u COLCON_PREFIX_PATH -u CMAKE_PREFIX_PATH \
  -u LD_LIBRARY_PATH -u PYTHONPATH -u PKG_CONFIG_PATH -u ROS_PACKAGE_PATH \
  -u AMENT_CURRENT_PREFIX -u COLCON_CURRENT_PREFIX \
  PATH=/usr/local/bin:/usr/bin:/bin CMAKE_BUILD_PARALLEL_LEVEL=2 \
  bash --noprofile --norc -c '
set -eo pipefail
source /opt/ros/humble/setup.bash
repo_root="$1"; output="$2"
cd "$output"
timeout --signal=TERM --kill-after=15s 1800s colcon --log-base "$output/log" build \
 --base-paths "$repo_root/ws/src/global_path_planner/route_planner" \
 "$repo_root/ws/src/global_path_planner/planning_fault" "$repo_root/ws/src/geo_lib" \
 "$repo_root/ws/src/messages/sta_common_msgs" "$repo_root/ws/src/messages/sta_nav_msgs" \
 "$repo_root/ws/src/messages/sta_nav_srvs" "$repo_root/ws/src/messages/route_map_srvs" \
 "$repo_root/ws/src/messages/communication_msgs" "$repo_root/ws/src/messages/module_diagnostics" \
 --build-base "$output/build" --install-base "$output/install" --parallel-workers 2 \
 --cmake-args -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=ON -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
 --event-handlers console_cohesion+
' _ "$repo_root" "$output"
