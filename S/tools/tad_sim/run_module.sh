#!/usr/bin/env bash
set -eo pipefail
root=$(cd -- "$(dirname -- "$0")/../.." && pwd)
name=$1
shift
case "$name" in
    P[0-9]*_Planning) module=module.py ;;
    C[0-9]*_Control) module=control_module.py ;;
    *) echo "主车模块注册名无效" >&2; exit 2 ;;
esac
export PLANNING_SIM_ROOT="$root" PLANNING_SIM_VEHICLE=t100
export T100_STATE="$root/runs/tad-sim" T100_MODULE_NAME="$name"
export TADSIM="$root/vendor/tadsim-1.0.0/opt/tadsim/resources/app"
unset LD_LIBRARY_PATH PYTHONPATH AMENT_PREFIX_PATH CMAKE_PREFIX_PATH COLCON_PREFIX_PATH
source /opt/ros/humble/setup.bash
prefix="$T100_STATE/modules/$name/install"
if [[ ! -f "$prefix/local_setup.bash" ]]; then
    echo "找不到已导入的 $name" >&2; exit 2
fi
COLCON_CURRENT_PREFIX="$prefix" source "$prefix/local_setup.bash"
export T100_ROS_LIBRARY_PATH="$LD_LIBRARY_PATH"
export LD_LIBRARY_PATH="$TADSIM/service/simdeps:$LD_LIBRARY_PATH"
export PYTHONPATH="$root/vendor/tad-python-sdk-1.0.0:$root/maps:$root:${PYTHONPATH:-}"
export PYTHONDONTWRITEBYTECODE=1
exec "$root/venv/bin/python" -u "$root/tools/tad_sim/$module" "$@"
