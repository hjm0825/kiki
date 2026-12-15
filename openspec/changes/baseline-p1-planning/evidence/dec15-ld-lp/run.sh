#!/bin/bash
# 参数一为独立 colcon 输出目录（含 build、install），参数二为新观测目录。
set -eo pipefail
dir=$(cd "$(dirname "$0")" && pwd)
root=$(realpath "$1")
mkdir -p "$2"
out=$(realpath "$2")
source /opt/ros/humble/setup.bash
source "$root/install/local_setup.bash"
export ROS_LOCALHOST_ONLY=1 ROS_DOMAIN_ID=162 ROS_LOG_DIR="$out/log"
for probe in ${3:-ld lp}; do
  python3 "$dir/build.py" "$probe" "$root" "$out"
  flags=(--ros-args)
  if [[ $probe == ld ]]; then
    flags+=(--params-file "$root/install/share/local_decision/config/local_decision.yaml" -p dynamic_decision.visualization.enabled:=false)
  else
    for config in vehicle gridmap_generator lidar control; do
      flags+=(--params-file "$root/install/share/local_path_planner/config/$config.yaml")
    done
  fi
  flags+=(--params-file "$root/install/share/p1_planning/config/planning.yaml")
  if [[ $probe == lp ]]; then
    python3 "$dir/geometry.py" > "$out/geometry.yaml"
    flags+=(--params-file "$out/geometry.yaml")
  fi
  (cd "$out"; "./$probe" "${flags[@]}" >"$probe.log" 2>&1)
done
