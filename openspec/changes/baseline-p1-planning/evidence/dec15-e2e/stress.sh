#!/usr/bin/env bash
# 独立 ROS 时间压力探针，未替换任何仓库或已导入的模块。
set -eo pipefail
here=$(cd "$(dirname "$0")" && pwd)
base=$PWD
out=$(mktemp -d /tmp/p1-timing.XXXXXX)
echo "$out"
git archive 81c17086 S/adapter S/tools S/maps S/vehicle S/release.json 算法/P1/src/move_base | tar xf - -C "$out"
cd "$out"
export HOME="$out/home" ROS_LOG_DIR="$out/ros" ROS_LOCALHOST_ONLY=1 ROS_DOMAIN_ID=30
mkdir "$HOME"
src="$out/算法/P1/src/move_base"
prefix="$base/S/runs/tad-sim/modules/P1_Planning/install"
export P1_DIR="$prefix" C1_DIR="$base/S/runs/tad-sim/modules/C1_Control/install"
source /opt/ros/humble/setup.bash
COLCON_CURRENT_PREFIX="$prefix" source "$prefix/local_setup.bash"
python3 - "$src/src/move_base.cpp" <<'PY'
import sys
from pathlib import Path
p = Path(sys.argv[1])
s = p.read_text()
timer = """
#include <chrono>
#include <cstdio>
struct BaselineTimer {
    const char *label;
    std::chrono::steady_clock::time_point start = std::chrono::steady_clock::now();
    ~BaselineTimer() {
        auto end = std::chrono::steady_clock::now();
        auto ns = [](auto d){return (long long) std::chrono::duration_cast<std::chrono::nanoseconds>(d).count();};
        std::fprintf(stderr, "P1_TIMER %s %lld %lld\\n", label, ns(start.time_since_epoch()), ns(end-start));
    }
};
"""
for needle,kind in [
    ('bool MoveBase::get_robot_pose(', 'pose_tf'),
    ('void MoveBase::publish_local_decision_input(', 'bridge'),
    ('void MoveBase::run_control_cycle(', 'cycle')]:
    assert s.count(needle) == 1
    i = s.index('{', s.index(needle)) + 1
    s = s[:i] + '\n  BaselineTimer probe{"'+kind+'"};' + s[i:]
p.write_text(timer+s)
PY
cmake -S "$src" -B build -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF -DCMAKE_INSTALL_PREFIX="$out/overlay" > configure.log
cmake --build build -j 2 --target install > compile.log 2>&1
export AMENT_PREFIX_PATH="$out/overlay:$AMENT_PREFIX_PATH"
export T100_MODULE_NAME=P1_Planning
export PYTHONPATH="$out/S:$out/S/maps:$out/S/tools/tad_sim:$PYTHONPATH"
export PYTHONDONTWRITEBYTECODE=1
cd "$out/S"
exec unshare --user --map-root-user --net --ipc bash -ec '
ip link set lo up
exec /usr/bin/python3 -u "$@"' run "$here/stress.py" "$@"
