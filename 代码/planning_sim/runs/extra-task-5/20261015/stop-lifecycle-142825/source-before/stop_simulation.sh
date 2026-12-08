#!/usr/bin/env bash
# Stop only the processes owned by start_simulation.sh.

set -Eeuo pipefail

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
STATE_DIR="$PROJECT_ROOT/runs/.simulation-session"

read_pid() {
  local file="$1"
  if [[ -f "$file" ]]; then
    local value
    value="$(<"$file")"
    [[ "$value" =~ ^[0-9]+$ ]] && printf '%s\n' "$value"
  fi
}

signal_process() {
  local pid="$1"
  local signal="$2"
  if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
    kill "-$signal" -- "-$pid" 2>/dev/null || \
      kill "-$signal" "$pid" 2>/dev/null || true
  fi
}

launcher_pid="$(read_pid "$STATE_DIR/launcher.pid" || true)"
ros_pid="$(read_pid "$STATE_DIR/ros.pid" || true)"
carla_pid="$(read_pid "$STATE_DIR/carla.pid" || true)"
carla_owned=0
[[ -f "$STATE_DIR/carla.owned" ]] && carla_owned="$(<"$STATE_DIR/carla.owned")"

if [[ -z "$launcher_pid" && -z "$ros_pid" && -z "$carla_pid" ]]; then
  printf '没有由一键脚本启动的活动会话。\n'
  exit 0
fi

signal_process "$ros_pid" INT
if [[ "$carla_owned" == "1" ]]; then
  signal_process "$carla_pid" TERM
fi
if [[ -n "$launcher_pid" ]] && kill -0 "$launcher_pid" 2>/dev/null; then
  kill -TERM "$launcher_pid" 2>/dev/null || true
fi

printf '已请求停止本次一键启动的仿真组件。\n'
