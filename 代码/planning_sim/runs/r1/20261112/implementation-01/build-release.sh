#!/usr/bin/env bash
# Isolated release build: immutable source snapshot, real package entrypoints.
set -euo pipefail
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "$script_dir/../../../.." && pwd)"
mode="${1:?ON or OFF}"
trial="${2:-01}"
[[ "$mode" == ON || "$mode" == OFF ]]
[[ "$trial" =~ ^[a-zA-Z0-9_-]+$ ]]
workspace="$script_dir/${mode,,}-$trial/ws"
python3 - "$repo_root" "$workspace" "$mode" <<'PY'
from pathlib import Path
import hashlib,json,shutil,sys
root,ws=map(Path,sys.argv[1:3]);mode=sys.argv[3]
assert not ws.exists(), 'Use a new trial ID; previous evidence stays intact'
packages=['messages/'+p for p in ('sta_common_msgs','sta_nav_msgs','sta_nav_srvs','route_map_srvs','communication_msgs','ld_logger_msgs')]
if mode=='ON': packages+=['messages/module_diagnostics']
packages+=['global_path_planner/planning_fault','global_path_planner/route_planner','geo_lib','messages/native_packaging']
for p in packages:
    shutil.copytree(root/'ws/src'/p,ws/'src'/p,ignore=shutil.ignore_patterns('.git','__pycache__','.pytest_cache','deb_tmp','*.pyc'))
files={str(p.relative_to(ws/'src')):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ws/'src').rglob('*') if p.is_file()}
(ws.parent/'source-files.json').write_text(json.dumps(files,indent=2)+'\n')
print('SNAPSHOT',ws,mode,len(files),flush=True)
PY
exec env -u AMENT_PREFIX_PATH -u COLCON_PREFIX_PATH -u CMAKE_PREFIX_PATH \
 -u LD_LIBRARY_PATH -u PYTHONPATH -u PKG_CONFIG_PATH -u ROS_PACKAGE_PATH \
 -u AMENT_CURRENT_PREFIX -u COLCON_CURRENT_PREFIX -u LEADOR_BUILD_ROOT \
 PATH=/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin ENABLE_MODULE_DIAGNOSTICS="$mode" \
 bash --noprofile --norc -c '
set -euo pipefail
set +u
source /opt/ros/humble/setup.bash
set -u
workspace="$1"; mode="$2"
for package in sta_common_msgs sta_nav_msgs sta_nav_srvs route_map_srvs communication_msgs ld_logger_msgs; do
  bash "$workspace/src/messages/$package/make.sh"
done
if [[ "$mode" == ON ]]; then
  bash "$workspace/src/messages/module_diagnostics/make.sh"
fi
bash "$workspace/src/geo_lib/make.sh"
bash "$workspace/src/global_path_planner/route_planner/make.sh"
' _ "$workspace" "$mode"
