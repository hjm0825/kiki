#!/usr/bin/env bash
# 在仓库根目录执行。独立的网络与 IPC 空间只保留回环接口。
set -eo pipefail
here=$(cd "$(dirname "$0")" && pwd)
base=$PWD
out=$(mktemp -d /tmp/p1-e2e.XXXXXX)
echo "$out"
git archive 81c17086 S/adapter S/tools S/maps S/vehicle S/release.json S/vendor/tad-python-sdk-1.0.0 | tar xf - -C "$out"
root=$out/S
ln -s "$base/S/vendor/tadsim-1.0.0" "$root/vendor/"
ln -s "$base/S/venv" "$root/"
state=$root/runs/tad-sim
mkdir -p "$state/modules"
cp -a "$base/S/runs/tad-sim/modules/"{P1_Planning,C1_Control} "$state/modules/"
cd "$root"
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$root/maps:$root:$root/tools/tad_sim"
export TADSIM="$root/vendor/tadsim-1.0.0/opt/tadsim/resources/app"
export ROS_DOMAIN_ID=30 ROS_LOCALHOST_ONLY=1 ROS_LOG_DIR="$out/ros"
export HOME="$out/home"
export XDG_RUNTIME_DIR="$out/runtime"
mkdir -m 700 "$XDG_RUNTIME_DIR"
mkdir "$HOME"
"$root/venv/bin/python" tools/tad_sim/profile.py "$TADSIM" "$state/native-profile"
exec unshare --user --map-root-user --net --ipc bash -ec '
ip link set lo up
exec venv/bin/python -u "$@"' run "$here/drive.py" "$@"
