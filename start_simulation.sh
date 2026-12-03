#!/usr/bin/env bash
# Zero-argument user entry point for the complete CARLA planning simulation.

set -Eeuo pipefail

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
CARLA_ROOT="$PROJECT_ROOT/vendor/carla-0.9.16"
CARLA_LAUNCHER="$CARLA_ROOT/CarlaUE4.sh"
export CARLA_PORT="${CARLA_PORT:-2000}"
PYTHON_BIN="$PROJECT_ROOT/venv/bin/python"
ROS_SETUP="/opt/ros/humble/setup.bash"
WORKSPACE_SETUP="$PROJECT_ROOT/ws/install/setup.bash"
DEFAULT_XODR_FILE="$PROJECT_ROOT/maps/ground/business_374x675.xodr"
DEFAULT_MAP_FILE="$PROJECT_ROOT/maps/imports/d6ec26c8798204ae/effective.json"
DEFAULT_AUDIT_FILE="$PROJECT_ROOT/maps/imports/d6ec26c8798204ae/audit.json"
DEFAULT_ORIGIN_X="-17.386095144857876"
DEFAULT_ORIGIN_Y="-302.9793381615383"
STATE_DIR="$PROJECT_ROOT/runs/.simulation-session"
STAMP="$(date +%Y%m%d-%H%M%S)"
RUN_DIR="$PROJECT_ROOT/log/startup-$STAMP"
LAUNCH_LOG="$RUN_DIR/one-click-launch.log"
WORLD_REPORT="$RUN_DIR/world.json"

CARLA_PID=""
ROS_PID=""
CARLA_OWNED=0
LOCK_OWNED=0
LIFECYCLE="$PROJECT_ROOT/tools/simulation_process.py"

fail() {
  printf '启动失败：%s\n' "$*" >&2
  exit 1
}

require_file() {
  [[ -f "$1" ]] || fail "缺少文件 $1"
}

pid_is_alive() {
  [[ "$1" =~ ^[0-9]+$ ]] && kill -0 "$1" 2>/dev/null
}

cleanup() {
  local status=$?
  trap - EXIT
  trap '' INT TERM
  local clean=1
  if [[ -n "$ROS_PID" && ! -f "$STATE_DIR/ros.identity.json" ]]; then clean=0; fi
  if [[ "$CARLA_OWNED" -eq 1 && ! -f "$STATE_DIR/carla.identity.json" ]]; then clean=0; fi
  if [[ -n "$ROS_PID" && -f "$STATE_DIR/ros.identity.json" ]]; then
    printf '\n正在等待 ROS2 仿真组件完整退出……\n'
    python3 "$LIFECYCLE" signal "$STATE_DIR/ros.identity.json" --owner-token "$PLANNING_SIM_SESSION" --signal INT || clean=0
    python3 "$LIFECYCLE" wait "$STATE_DIR/ros.identity.json" --owner-token "$PLANNING_SIM_SESSION" --seconds 80 --group || clean=0
  fi
  if [[ "$clean" -eq 1 && "$CARLA_OWNED" -eq 1 && -n "$CARLA_PID" ]]; then
    printf 'ROS 已退出，正在停止本次 CARLA……\n'
    python3 "$LIFECYCLE" signal "$STATE_DIR/carla.identity.json" --owner-token "$PLANNING_SIM_SESSION" --signal TERM --group || clean=0
    python3 "$LIFECYCLE" wait "$STATE_DIR/carla.identity.json" --owner-token "$PLANNING_SIM_SESSION" --seconds 30 --group || clean=0
  fi
  if [[ "$clean" -eq 1 && -f "$STATE_DIR/launcher.pid" ]] &&
      [[ "$(<"$STATE_DIR/launcher.pid")" == "$$" ]]; then
    rm -f -- "$STATE_DIR/launcher.pid" "$STATE_DIR/ros.pid" \
      "$STATE_DIR/carla.pid" "$STATE_DIR/carla.owned" "$STATE_DIR/run_dir" \
      "$STATE_DIR/launcher.identity.json" "$STATE_DIR/ros.identity.json" "$STATE_DIR/carla.identity.json"
    if [[ "$LOCK_OWNED" -eq 1 ]]; then rmdir -- "$STATE_DIR/owner.lock"; fi
    printf '本会话进程已退出。日志：%s\n' "$RUN_DIR"
  else
    printf '停止未完整确认，保留会话记录；不继续关闭 CARLA 或清理状态。日志：%s\n' "$RUN_DIR" >&2
    status=1
  fi
  exit "$status"
}

on_signal() {
  exit 130
}

trap cleanup EXIT
trap on_signal INT TERM

require_file "$CARLA_LAUNCHER"
require_file "$PYTHON_BIN"
require_file "$ROS_SETUP"
require_file "$WORKSPACE_SETUP"
require_file "$DEFAULT_XODR_FILE"
require_file "$DEFAULT_MAP_FILE"
require_file "$DEFAULT_AUDIT_FILE"

mapfile -t MAP_CONFIG < <(
  PYTHONPATH="$PROJECT_ROOT/ws/src/carla_sim_adapter" \
    "$PYTHON_BIN" -m carla_sim_adapter.map_bundle \
    --project-root "$PROJECT_ROOT" \
    --default-map "$DEFAULT_MAP_FILE" \
    --default-audit "$DEFAULT_AUDIT_FILE" \
    --default-xodr "$DEFAULT_XODR_FILE" \
    --default-origin-x "$DEFAULT_ORIGIN_X" \
    --default-origin-y "$DEFAULT_ORIGIN_Y"
)
[[ "${#MAP_CONFIG[@]}" -eq 6 ]] || fail "活动地图配置解析失败"
MAP_FILE="${MAP_CONFIG[0]}"
AUDIT_FILE="${MAP_CONFIG[1]}"
XODR_FILE="${MAP_CONFIG[2]}"
MAP_ORIGIN_X="${MAP_CONFIG[3]}"
MAP_ORIGIN_Y="${MAP_CONFIG[4]}"
SCENE_EPOCH="${MAP_CONFIG[5]}"
require_file "$MAP_FILE"
require_file "$AUDIT_FILE"
require_file "$XODR_FILE"

mkdir -p -- "$RUN_DIR" "$STATE_DIR"
if ! mkdir -- "$STATE_DIR/owner.lock" 2>/dev/null; then
  trap - EXIT INT TERM
  fail "另一个会话持有启动/停止锁；拒绝并发覆盖"
fi
LOCK_OWNED=1
if [[ -f "$STATE_DIR/launcher.pid" || -f "$STATE_DIR/run_dir" ]]; then
  rmdir -- "$STATE_DIR/owner.lock"
  trap - EXIT INT TERM
  fail "已有尚未解决的会话记录；拒绝覆盖，请先核对原会话退出证据"
fi
export PLANNING_SIM_SESSION="$(python3 -c 'import uuid; print(uuid.uuid4().hex)')"
printf '%s\n' "$$" >"$STATE_DIR/launcher.pid"
python3 "$LIFECYCLE" remember "$STATE_DIR/launcher.identity.json" --pid "$$"
printf '%s\n' "$RUN_DIR" >"$STATE_DIR/run_dir"

exec > >(tee -a "$LAUNCH_LOG") 2>&1

printf '=== 决策规划仿真一键启动 ===\n'
printf '运行目录：%s\n' "$RUN_DIR"

# Refuse duplicate ROS2 control nodes before changing the CARLA world.
existing_nodes="$(
  set +u
  source "$ROS_SETUP"
  source "$WORKSPACE_SETUP"
  set -u
  export ROS_DOMAIN_ID=173
  export ROS_LOCALHOST_ONLY=1
  timeout 5 ros2 node list 2>/dev/null || true
)"
if printf '%s\n' "$existing_nodes" | grep -Eq \
    '^/(map_switch_supervisor|carla_runtime|carla_scene_manager|route_planner_node|s7_rviz)$'; then
  fail "ROS_DOMAIN_ID=173 中已有仿真节点；请先停止旧会话，避免重复控制车辆"
fi

# Probe before starting a server so an independently managed CARLA can be reused.
if env -u LD_LIBRARY_PATH -u AMENT_PREFIX_PATH -u COLCON_PREFIX_PATH \
    -u CMAKE_PREFIX_PATH -u QT_PLUGIN_PATH -u QML2_IMPORT_PATH \
    PYTHONPATH="$PROJECT_ROOT/ws/src/carla_sim_adapter" \
    "$PYTHON_BIN" -m carla_sim_adapter.world_loader \
    --probe-only --port "$CARLA_PORT" --wait-seconds 2 >/dev/null 2>&1; then
  printf '[1/4] 检测到 CARLA，复用现有服务端。\n'
else
  printf '[1/4] 正在后台启动 CARLA（GPU 离屏渲染）……\n'
  setsid env \
    -u LD_LIBRARY_PATH -u AMENT_PREFIX_PATH -u COLCON_PREFIX_PATH \
    -u CMAKE_PREFIX_PATH -u PYTHONPATH -u QT_PLUGIN_PATH \
    -u QML2_IMPORT_PATH \
    PLANNING_SIM_ROLE=carla "$CARLA_LAUNCHER" -carla-rpc-port="$CARLA_PORT" -quality-level=Low -RenderOffScreen -ResX=1280 -ResY=720 \
    -nosound >"$RUN_DIR/carla-server.log" 2>&1 &
  CARLA_PID=$!
  CARLA_OWNED=1
  python3 "$LIFECYCLE" remember "$STATE_DIR/carla.identity.json" --pid "$CARLA_PID" --group --role carla
  printf '%s\n' "$CARLA_PID" >"$STATE_DIR/carla.pid"
  printf '1\n' >"$STATE_DIR/carla.owned"
fi

printf '[2/4] 等待 CARLA 并加载业务物理场地……\n'
env -u LD_LIBRARY_PATH -u AMENT_PREFIX_PATH -u COLCON_PREFIX_PATH \
  -u CMAKE_PREFIX_PATH -u QT_PLUGIN_PATH -u QML2_IMPORT_PATH \
  PYTHONPATH="$PROJECT_ROOT/ws/src/carla_sim_adapter" \
  "$PYTHON_BIN" -m carla_sim_adapter.world_loader "$XODR_FILE" \
  --port "$CARLA_PORT" --wait-seconds 120 --report "$WORLD_REPORT"

# Load all runtime environments here; the user exports no parameters.
unset LD_LIBRARY_PATH QT_PLUGIN_PATH QML2_IMPORT_PATH GTK_PATH || true
set +u
source "$ROS_SETUP"
source "$WORKSPACE_SETUP"
set -u
export PLANNING_SIM_ROOT="$PROJECT_ROOT"
export PLANNING_SIM_VEHICLE="${PLANNING_SIM_VEHICLE:-t100}"
# The web trial can run without a recorder. Standalone ROS launches retain their
# established recording default, and the operator can enable it here explicitly.
export PLANNING_SIM_RECORDING="${PLANNING_SIM_RECORDING:-false}"
export ROS_DOMAIN_ID=173
export ROS_LOCALHOST_ONLY=1
export ROS_LOG_DIR="$RUN_DIR/ros-log"
mkdir -p -- "$ROS_LOG_DIR" "$RUN_DIR/glog"

printf '[3/4] 正在启动算法、控制器、场景管理和网页工作台……\n'
setsid env PLANNING_SIM_ROLE=ros python3 "$LIFECYCLE" exec-child ros2 launch carla_sim_adapter simulation.launch.py \
  web:=true rviz:="${PLANNING_SIM_RVIZ:-false}" \
  map_file:="$MAP_FILE" \
  audit_file:="$AUDIT_FILE" \
  xodr_file:="$XODR_FILE" \
  map_origin_x:="$MAP_ORIGIN_X" \
  map_origin_y:="$MAP_ORIGIN_Y" \
  scene_epoch:="$SCENE_EPOCH" \
  log_root:="$RUN_DIR/glog" \
  python_executable:="$PYTHON_BIN" \
  session_dir:="$RUN_DIR" &
ROS_PID=$!
python3 "$LIFECYCLE" remember "$STATE_DIR/ros.identity.json" --pid "$ROS_PID" --group --role ros
printf '%s\n' "$ROS_PID" >"$STATE_DIR/ros.pid"

for ((i=0; i<600; i++)); do
  [[ -s "$RUN_DIR/web-url" ]] && break
  pid_is_alive "$ROS_PID" || break
  sleep .2
done
[[ -s "$RUN_DIR/web-url" ]] || fail "网页服务未就绪，请查看 $LAUNCH_LOG"
WEB_URL="$(<"$RUN_DIR/web-url")"
printf '网页工作台：%s\n' "$WEB_URL"
if [[ "${PLANNING_SIM_OPEN_BROWSER:-1}" == 1 ]]; then
  xdg-open "$WEB_URL" >"$RUN_DIR/browser.log" 2>&1 &
fi

ready=0
last_status=""
ready_deadline=$((SECONDS + 45))
while ((SECONDS < ready_deadline)); do
  if ! pid_is_alive "$ROS_PID"; then
    break
  fi
  last_status="$(timeout 3 ros2 topic echo --once /sim/status \
    carla_sim_msgs/msg/SimStatus 2>/dev/null || true)"
  if grep -q '^carla_connected: true$' <<<"$last_status" &&
      grep -q '^truth_ready: true$' <<<"$last_status" &&
      grep -q '^map_ready: true$' <<<"$last_status" &&
      grep -q '^algorithms_ready: true$' <<<"$last_status" &&
      grep -q '^tracker_ready: true$' <<<"$last_status"; then
    ready=1
    break
  fi
  sleep 1
done
if [[ "$ready" -eq 1 ]]; then
  printf '[4/4] 五项状态均已就绪。请在网页工作台运行导航：%s\n' "$WEB_URL"
else
  printf '[4/4] 警告：45 秒内未达到完整就绪状态；最后状态如下：\n%s\n' \
    "$last_status" >&2
fi
printf '关闭方式：在本终端按 Ctrl+C，或另开终端运行 %s/stop_simulation.sh\n' "$PROJECT_ROOT"

set +e
wait "$ROS_PID"
status=$?
set -e
exit "$status"
