#!/usr/bin/env bash
# Verify one immutable release snapshot and its actual extracted DEBs.
set -euo pipefail
base="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
mode="${1:?ON or OFF}"; [[ "$mode" == ON || "$mode" == OFF ]]
trial="${2:-03}"; [[ "$trial" =~ ^[0-9]+$ ]]
variant="${mode,,}"; release="$base/$variant-release-$trial/ws"
build="$release/build_out/et10-native-$variant"
set +u
source /opt/ros/humble/setup.bash
source "$build/install/setup.bash"
set -u
export ENABLE_MODULE_DIAGNOSTICS="$mode" ROS_LOCALHOST_ONLY=1
if [[ "$mode" == ON ]]; then export ROS_DOMAIN_ID=184; else export ROS_DOMAIN_ID=183; fi
export ROS_LOG_DIR="$base/$variant-test-ros-$trial"
packages=(route_planner planning_fault)
if [[ "$mode" == ON ]]; then packages+=(module_diagnostics); fi
colcon --log-base "$base/$variant-test-log-$trial" test --base-paths "$release/src/global_path_planner" "$release/src/messages" --build-base "$build/build" --install-base "$build/install" --packages-select "${packages[@]}" --event-handlers console_direct+ > "$base/$variant-tests-$trial.log" 2>&1
colcon test-result --test-result-base "$build/build" --verbose >> "$base/$variant-tests-$trial.log"
python3 - "$base" "$variant" "$trial" <<'PY'
import hashlib,json,pathlib,subprocess,sys
base=pathlib.Path(sys.argv[1]);variant,trial=sys.argv[2:];ws=base/(variant+'-release-'+trial)/'ws'
out=base/(variant+'-extracted-'+trial);out.mkdir(exist_ok=False)
receipts=[]
for deb in sorted((ws/'build_out/debs').glob('*.deb')):
 receipt=json.loads(deb.with_suffix('.json').read_text())
 assert hashlib.sha256(deb.read_bytes()).hexdigest()==receipt['deb_sha256']
 assert receipt['architecture']=='amd64'
 assert receipt['module_diagnostics']==variant.upper()
 subprocess.run(['dpkg-deb','-x',str(deb),str(out)],check=True)
 receipts.append(receipt)
assert len(receipts)==(9 if variant=='on' else 8)
gp=next(r for r in receipts if r['package']=='route_planner')
assert gp['ros_version']=='3.0.3'
assert gp['contained_ros_packages']==['route_planner','planning_fault']
assert any('ld-logger-msgs' in d for d in gp['dependencies'])
assert any('module-diagnostics' in d for d in gp['dependencies'])==(variant=='on')
prefix=out/'opt/ros/humble'
assert (prefix/'share/planning_fault/package.xml').is_file()
assert (prefix/'share/ld_logger_msgs/msg/MqttLogger.msg').is_file()
# Check the immutable snapshot's source identity against current active files.
root=base.parents[3]
files=json.loads((ws.parent/'source-files.json').read_text());changed=[]
for rel,digest in files.items():
 p=root/'ws/src'/rel
 if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=digest:changed.append(rel)
assert not changed,changed
(base/(variant+'-inspection-'+trial+'.json')).write_text(json.dumps({'status':'PASS','packages':len(receipts),'snapshot_files':len(files),'current_source_matches':True,'gp':gp},indent=2))
PY
prefix="$base/$variant-extracted-$trial/opt/ros/humble"
# Use only the delivered SDK and system ROS; never source the active workspace.
export AMENT_PREFIX_PATH="$prefix:/opt/ros/humble" CMAKE_PREFIX_PATH="$prefix:/opt/ros/humble"
export LD_LIBRARY_PATH="$prefix/lib:/opt/ros/humble/lib:/opt/ros/humble/lib/x86_64-linux-gnu"
export PYTHONPATH="$prefix/local/lib/python3.10/dist-packages:$prefix/lib/python3.10/site-packages:/opt/ros/humble/local/lib/python3.10/dist-packages:/opt/ros/humble/lib/python3.10/site-packages"
unset COLCON_PREFIX_PATH
cmake -S "$base/consumer" -B "$base/$variant-consumer-$trial" > "$base/$variant-consumer-$trial.log" 2>&1
cmake --build "$base/$variant-consumer-$trial" -j2 >> "$base/$variant-consumer-$trial.log" 2>&1
args=()
if [[ "$mode" == ON && -f "$base/off-deb-node-$trial/map-input.json" ]]; then
  args+=(--map-input "$base/off-deb-node-$trial/map-input.json")
fi
timeout 180 python3 "$base/probe_r1.py" --install "$prefix" --merged --observer "$base/$variant-consumer-$trial/logger_observer" --output "$base/$variant-deb-node-$trial" --mode "$mode" "${args[@]}" > "$base/$variant-deb-node-$trial.log" 2>&1
