#!/usr/bin/env bash
set -eo pipefail
if [[ $# != 1 ]]; then
    echo "用法：$0 <独立构建输出目录>" >&2
    exit 2
fi
source_root=$(cd -- "$(dirname -- "$0")" && pwd)
mkdir -p -- "$1"
output=$(cd -- "$1" && pwd)
case "$output/" in
  "$source_root/"*) echo "请将构建产物放在源码包外" >&2; exit 2 ;;
esac
cd "$output"
unset AMENT_PREFIX_PATH CMAKE_PREFIX_PATH COLCON_PREFIX_PATH PYTHONPATH LD_LIBRARY_PATH
export PATH=/usr/local/bin:/usr/bin:/bin
source /opt/ros/humble/setup.bash
set -u
export ENABLE_MODULE_DIAGNOSTICS=ON
export CMAKE_BUILD_PARALLEL_LEVEL="${CMAKE_BUILD_PARALLEL_LEVEL:-2}"
export MAKEFLAGS="-j$CMAKE_BUILD_PARALLEL_LEVEL"
exec colcon --log-base "$output/log" build --base-paths "$source_root/src" \
    --build-base "$output/build" --install-base "$output/install" --merge-install \
    --parallel-workers "${PLANNING_SIM_BUILD_WORKERS:-3}" --cmake-args \
    -DBUILD_TESTING=OFF -DCMAKE_BUILD_TYPE=Release
