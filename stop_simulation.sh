#!/usr/bin/env bash
# The launcher remains the single shutdown owner; do not signal children twice.
set -Eeuo pipefail
PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
STATE_DIR="$PROJECT_ROOT/runs/.simulation-session"
LIFECYCLE="$PROJECT_ROOT/tools/simulation_process.py"
if [[ ! -f "$STATE_DIR/launcher.pid" ]]; then
  if [[ -e "$STATE_DIR/owner.lock" || -f "$STATE_DIR/run_dir" || -f "$STATE_DIR/ros.pid" || -f "$STATE_DIR/carla.pid" ]]; then
    printf '会话状态不完整，拒绝宣告已停止；请核验保留记录。\n' >&2
    exit 1
  fi
  printf '没有由一键脚本启动的活动会话。\n'
  exit 0
fi
if [[ ! -f "$STATE_DIR/launcher.identity.json" ]]; then
  printf '会话缺少实际启动身份；拒绝对仅有PID的旧记录发送信号，请先核对进程。\n' >&2
  exit 1
fi
python3 "$LIFECYCLE" stop "$STATE_DIR/launcher.identity.json" --signal TERM --seconds 125
if [[ -f "$STATE_DIR/launcher.pid" ]]; then
  printf '停止未确认完整退出，保留状态和日志供检查。\n' >&2
  exit 1
fi
printf '本会话已顺序停止并确认退出。\n'
