#!/bin/bash
set -eo pipefail
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../../../.." && pwd)
source /opt/ros/humble/setup.bash
source "$root/S/runs/tad-sim/modules/C1_Control/install/local_setup.bash"
source "$root/S/runs/tad-sim/modules/P1_Planning/install/local_setup.bash"
export PYTHONPATH="$root/S:$PYTHONPATH" ROS_DOMAIN_ID=162 ROS_LOCALHOST_ONLY=1 T100_MODULE_NAME=P1_Planning
out=$(realpath "$1")
mkdir -p "$out"
export ROS_LOG_DIR="$out/roslog"
cd "$out"
shift
python3 -B "$here/live.py" "$@"
