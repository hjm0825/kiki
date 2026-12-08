#!/usr/bin/env bash
# Zero-argument user entry point for the complete CARLA planning simulation.

set -Eeuo pipefail

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
CARLA_ROOT="$PROJECT_ROOT/vendor/carla-0.9.16"
CARLA_LAUNCHER="$CARLA_ROOT/CarlaUE4.sh"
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

stop_group() {
  local pid="$1"
  local signal="$2"
  if pid_is_alive "$pid"; then
    kill "-$signal" -- "-$pid" 2>/dev/null || \
      kill "-$signal" "$pid" 2>/dev/null || true
  fi
}

cleanup() {
  local status=$?
  trap - EXIT INT TERM
  if [[ -n "$ROS_PID" ]]; then
    printf '\n正在停止 ROS2 仿真组件……\n'
    stop_group "$ROS_PID" INT
  fi
  if [[ "$CARLA_OWNED" -eq 1 && -n "$CARLA_PID" ]]; then
    printf '正在停止本次启动的 CARLA……\n'
    stop_group "$CARLA_PID" TERM
  fi
  if [[ -f "$STATE_DIR/launcher.pid" ]] &&
      [[ "$(<"$STATE_DIR/launcher.pid")" == "$$" ]]; then
    rm -f -- "$STATE_DIR/launcher.pid" "$STATE_DIR/ros.pid" \
      "$STATE_DIR/carla.pid" "$STATE_DIR/carla.owned" "$STATE_DIR/run_dir"
  fi
  if [[ "$status" -eq 0 ]]; then
    printf '仿真已停止。日志保存在 %s\n' "$RUN_DIR"
  else
    printf '仿真已退出（状态码 %s）。请查看 %s\n' "$status" "$LAUNCH_LOG" >&2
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
if [[ -f "$STATE_DIR/launcher.pid" ]]; then
  previous_pid="$(<"$STATE_DIR/launcher.pid")"
  if pid_is_alive "$previous_pid"; then
    fail "一键仿真已经在运行（PID $previous_pid）；请使用 stop_simulation.sh 或在原终端按 Ctrl+C"
  fi
fi
printf '%s\n' "$$" >"$STATE_DIR/launcher.pid"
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
    --probe-only --wait-seconds 2 >/dev/null 2>&1; then
  printf '[1/4] 检测到 CARLA，复用现有服务端。\n'
else
  printf '[1/4] 正在启动 CARLA（低画质，1280×720）……\n'
  setsid env \
    -u LD_LIBRARY_PATH -u AMENT_PREFIX_PATH -u COLCON_PREFIX_PATH \
    -u CMAKE_PREFIX_PATH -u PYTHONPATH -u QT_PLUGIN_PATH \
    -u QML2_IMPORT_PATH \
    "$CARLA_LAUNCHER" -quality-level=Low -windowed -ResX=1280 -ResY=720 \
    -nosound >"$RUN_DIR/carla-server.log" 2>&1 &
  CARLA_PID=$!
  CARLA_OWNED=1
  printf '%s\n' "$CARLA_PID" >"$STATE_DIR/carla.pid"
  printf '1\n' >"$STATE_DIR/carla.owned"
fi

printf '[2/4] 等待 CARLA 并加载业务物理场地……\n'
env -u LD_LIBRARY_PATH -u AMENT_PREFIX_PATH -u COLCON_PREFIX_PATH \
  -u CMAKE_PREFIX_PATH -u QT_PLUGIN_PATH -u QML2_IMPORT_PATH \
  PYTHONPATH="$PROJECT_ROOT/ws/src/carla_sim_adapter" \
  "$PYTHON_BIN" -m carla_sim_adapter.world_loader "$XODR_FILE" \
  --wait-seconds 120 --report "$WORLD_REPORT"

# Load all runtime environments here; the user exports no parameters.
unset LD_LIBRARY_PATH QT_PLUGIN_PATH QML2_IMPORT_PATH GTK_PATH || true
set +u
source "$ROS_SETUP"
source "$WORKSPACE_SETUP"
set -u
export PLANNING_SIM_ROOT="$PROJECT_ROOT"
export ROS_DOMAIN_ID=173
export ROS_LOCALHOST_ONLY=1
export ROS_LOG_DIR="$RUN_DIR/ros-log"
mkdir -p -- "$ROS_LOG_DIR" "$RUN_DIR/glog"

printf '[3/4] 正在启动算法、控制器、场景管理和 RViz2……\n'
setsid ros2 launch carla_sim_adapter simulation.launch.py \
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
printf '%s\n' "$ROS_PID" >"$STATE_DIR/ros.pid"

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
  printf '[4/4] 五项状态均已就绪。请直接在 RViz2 的 Planning Simulation 面板操作。\n'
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
