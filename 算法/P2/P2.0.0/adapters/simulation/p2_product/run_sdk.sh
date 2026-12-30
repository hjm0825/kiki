#!/usr/bin/env bash
set -eo pipefail
role=$1
shift
case "$role" in
  P2Product_Planning|C1Product_Control) ;;
  *) echo "Unregistered simulation module" >&2; exit 2 ;;
esac
source_root=$(cd -- "$(dirname -- "$0")/../../.." && pwd)
project=${P2_PROJECT:?}
root="$project/S"
: "${P2_STATE:?}" "${P2_CONTROL_PREFIX:?}"
export P2_ROLE="$role" TADSIM="$root/vendor/tadsim-1.0.0/opt/tadsim/resources/app"
unset LD_LIBRARY_PATH PYTHONPATH AMENT_PREFIX_PATH CMAKE_PREFIX_PATH COLCON_PREFIX_PATH
source /opt/ros/humble/setup.bash
source "$P2_CONTROL_PREFIX/local_setup.bash"
export LD_LIBRARY_PATH="$TADSIM/service/simdeps:$LD_LIBRARY_PATH"
export PYTHONPATH="$source_root/adapters/simulation:$source_root/tools:$source_root:$project:$root/vendor/tad-python-sdk-1.0.0:$root/maps:$root:$root/tools/tad_sim:${PYTHONPATH:-}"
export PYTHONDONTWRITEBYTECODE=1 ROS_LOCALHOST_ONLY=1 ROS_DOMAIN_ID=156
exec "$root/venv/bin/python" -B -u -m p2_product.sdk "$@"
