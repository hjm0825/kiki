#!/usr/bin/env bash
# Rebuild the local CARLA/venv/colcon environment from a slim Git clone.

set -Eeuo pipefail

# Reject a vehicle build before any environment installation or extraction.
if [[ "${ENABLE_MODULE_DIAGNOSTICS-ON}" != "ON" ]]; then
  printf '仿真恢复要求 ENABLE_MODULE_DIAGNOSTICS=ON；装车请使用独立 make.sh 打包。\n' >&2
  exit 1
fi
export ENABLE_MODULE_DIAGNOSTICS=ON

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PACKAGE_ARCHIVE="$PROJECT_ROOT/packages/CARLA_0.9.16.tar.gz"
VENDOR_ROOT="$PROJECT_ROOT/vendor"
CARLA_ROOT="$VENDOR_ROOT/carla-0.9.16"
VENV_ROOT="$PROJECT_ROOT/venv"
ROS_SETUP="/opt/ros/humble/setup.bash"
WORKSPACE_ROOT="$PROJECT_ROOT/ws"
EXPECTED_ARCHIVE_BYTES="8346095504"
EXPECTED_ARCHIVE_SHA256="09e3ebb28df17962f0c997e66f4b914ad5ea6f1d6a6dbbf13c9f87eb38346d57"
PARALLEL_WORKERS="${PLANNING_SIM_BUILD_WORKERS:-4}"
STAMP="$(date +%Y%m%d-%H%M%S)"
RUN_DIR="$PROJECT_ROOT/runs/restore/$STAMP"
RESTORE_LOG="$RUN_DIR/restore.log"
RESULT_FILE="$RUN_DIR/result.md"
EXTRACT_STAGE=""

mkdir -p -- "$RUN_DIR"
exec > >(tee -a "$RESTORE_LOG") 2>&1

fail() {
  printf '恢复失败：%s\n' "$*" >&2
  return 1
}

require_file() {
  [[ -f "$1" ]] || fail "缺少文件 $1"
}

require_command() {
  command -v "$1" >/dev/null 2>&1 || fail "缺少命令 $1"
}

write_result() {
  local status="$1"
  local detail="$2"
  {
    printf '# 环境恢复结果\n\n'
    printf -- '- 时间：%s\n' "$(date --iso-8601=seconds)"
    printf -- '- 工程：`%s`\n' "$PROJECT_ROOT"
    printf -- '- 状态：**%s**\n' "$status"
    printf -- '- 详情：%s\n' "$detail"
    printf -- '- 日志：`%s`\n' "$RESTORE_LOG"
  } >"$RESULT_FILE"
}

finish() {
  local status=$?
  trap - EXIT INT TERM
  if [[ -n "$EXTRACT_STAGE" && -d "$EXTRACT_STAGE" ]]; then
    case "$EXTRACT_STAGE" in
      "$VENDOR_ROOT"/.carla-0.9.16.extracting.*)
        rm -rf -- "$EXTRACT_STAGE"
        ;;
      *)
        printf '拒绝清理异常临时路径：%s\n' "$EXTRACT_STAGE" >&2
        ;;
    esac
  fi
  if [[ "$status" -eq 0 ]]; then
    write_result PASS "CARLA、Python 环境和 ROS2 工作区已恢复并完成安装态检查"
    printf '恢复完成。报告：%s\n' "$RESULT_FILE"
  else
    write_result FAIL "恢复过程失败；读取 restore.log 中第一个有效错误"
    printf '恢复失败。报告：%s\n' "$RESULT_FILE" >&2
  fi
  exit "$status"
}

trap finish EXIT
trap 'exit 130' INT TERM

printf '=== Planning Simulation 环境恢复 ===\n'
printf '工程目录：%s\n' "$PROJECT_ROOT"

for command_name in python3 tar sha256sum stat cmake g++ colcon; do
  require_command "$command_name"
done
if [[ -f "$PROJECT_ROOT/.gitmodules" ]]; then
  require_command git
  module_status="$(git -C "$PROJECT_ROOT" submodule status --recursive)" || \
    fail "无法读取子模块版本状态；请核对当前 Git 工作区"
  if [[ "$module_status" =~ (^|$'\n')[-U] ]]; then
    fail "子模块未初始化或存在冲突。请先核对本地修改，再在公司内网于工程根执行 git submodule update --init --recursive；本脚本不自动联网或覆盖模块。"
  fi
  printf '当前子模块版本（+ 表示开发提交尚未与父库引用一致）：\n%s\n' "$module_status"
fi
require_file "$ROS_SETUP"
require_file "$WORKSPACE_ROOT/src/carla_sim_adapter/package.xml"
require_file "$PROJECT_ROOT/maps/ground/business_374x675.xodr"
require_file "$PROJECT_ROOT/maps/imports/d6ec26c8798204ae/effective.json"
require_file "$PROJECT_ROOT/maps/imports/d6ec26c8798204ae/audit.json"

python_version="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
[[ "$python_version" == "3.10" ]] || \
  fail "需要 Python 3.10，当前为 $python_version"

if [[ -f /etc/os-release ]]; then
  # shellcheck disable=SC1091
  source /etc/os-release
  [[ "${ID:-}" == "ubuntu" && "${VERSION_ID:-}" == "22.04" ]] || \
    fail "需要 Ubuntu 22.04，当前为 ${ID:-unknown} ${VERSION_ID:-unknown}"
fi

if [[ -f "$CARLA_ROOT/CarlaUE4.sh" && \
      -f "$CARLA_ROOT/PythonAPI/carla/dist/carla-0.9.16-cp310-cp310-manylinux_2_31_x86_64.whl" ]]; then
  printf '[1/6] 复用现有 CARLA 0.9.16。\n'
elif [[ -e "$CARLA_ROOT" ]]; then
  fail "CARLA 目标目录存在但不完整：$CARLA_ROOT"
else
  printf '[1/6] 校验 CARLA 安装包……\n'
  require_file "$PACKAGE_ARCHIVE"
  archive_bytes="$(stat -c %s "$PACKAGE_ARCHIVE")"
  [[ "$archive_bytes" == "$EXPECTED_ARCHIVE_BYTES" ]] || \
    fail "CARLA 包大小错误：$archive_bytes，预期 $EXPECTED_ARCHIVE_BYTES"
  read -r archive_sha256 _ < <(sha256sum "$PACKAGE_ARCHIVE")
  [[ "$archive_sha256" == "$EXPECTED_ARCHIVE_SHA256" ]] || \
    fail "CARLA 包 SHA256 错误：$archive_sha256"

  mkdir -p -- "$VENDOR_ROOT"
  EXTRACT_STAGE="$VENDOR_ROOT/.carla-0.9.16.extracting.$$"
  [[ ! -e "$EXTRACT_STAGE" ]] || fail "临时目录已存在：$EXTRACT_STAGE"
  mkdir -- "$EXTRACT_STAGE"
  printf '[2/6] 解压 CARLA，可能需要数分钟……\n'
  tar --extract --gzip --file "$PACKAGE_ARCHIVE" \
    --directory "$EXTRACT_STAGE" --no-same-owner
  require_file "$EXTRACT_STAGE/CarlaUE4.sh"
  require_file "$EXTRACT_STAGE/PythonAPI/carla/dist/carla-0.9.16-cp310-cp310-manylinux_2_31_x86_64.whl"
  mv -- "$EXTRACT_STAGE" "$CARLA_ROOT"
  EXTRACT_STAGE=""
fi

printf '[3/6] 准备 Python 虚拟环境……\n'
if [[ ! -x "$VENV_ROOT/bin/python" ]]; then
  [[ ! -e "$VENV_ROOT" ]] || fail "venv 目录存在但不完整：$VENV_ROOT"
  python3 -m venv --system-site-packages "$VENV_ROOT"
fi
grep -q '^include-system-site-packages = true$' "$VENV_ROOT/pyvenv.cfg" || \
  fail "venv 未启用 system-site-packages：$VENV_ROOT/pyvenv.cfg"

CARLA_WHEEL="$CARLA_ROOT/PythonAPI/carla/dist/carla-0.9.16-cp310-cp310-manylinux_2_31_x86_64.whl"
if ! "$VENV_ROOT/bin/python" -c 'import carla' >/dev/null 2>&1; then
  "$VENV_ROOT/bin/python" -m pip install --no-index --no-deps "$CARLA_WHEEL"
fi
venv_python_version="$("$VENV_ROOT/bin/python" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
[[ "$venv_python_version" == "3.10" ]] || \
  fail "venv 需要 Python 3.10，当前为 $venv_python_version"
installed_carla_version="$("$VENV_ROOT/bin/python" -c 'import importlib.metadata; print(importlib.metadata.version("carla"))')"
[[ "$installed_carla_version" == "0.9.16" ]] || \
  fail "venv 中 carla 版本错误：$installed_carla_version"

printf '[4/6] 验证 CARLA 与 ROS2 Python 共存……\n'
set +u
# shellcheck disable=SC1090
source "$ROS_SETUP"
set -u
require_command ros2
"$VENV_ROOT/bin/python" -c 'import carla, rclpy, numpy, yaml; from PIL import Image; print("CARLA, ROS and workbench imports: PASS")'

[[ "$PARALLEL_WORKERS" =~ ^[1-9][0-9]*$ ]] || \
  fail "PLANNING_SIM_BUILD_WORKERS 必须为正整数"
printf '[5/6] 统一构建 ROS2 工作区（parallel-workers=%s）……\n' "$PARALLEL_WORKERS"
(
  set +u
  # shellcheck disable=SC1090
  source "$ROS_SETUP"
  # shellcheck disable=SC1091
  source "$VENV_ROOT/bin/activate"
  set -u
  cd -- "$WORKSPACE_ROOT"
  colcon build --symlink-install --parallel-workers "$PARALLEL_WORKERS"
)

printf '[6/6] 检查安装态入口……\n'
require_file "$WORKSPACE_ROOT/install/setup.bash"
set +u
# shellcheck disable=SC1090
source "$ROS_SETUP"
# shellcheck disable=SC1090
source "$WORKSPACE_ROOT/install/setup.bash"
set -u

for package_name in carla_sim_msgs carla_sim_adapter carla_sim_rviz_panel \
  move_base route_map_server; do
  ros2 pkg prefix "$package_name" >/dev/null || \
    fail "安装态缺少 ROS2 包 $package_name"
done
require_file "$WORKSPACE_ROOT/install/carla_sim_adapter/share/carla_sim_adapter/launch/simulation.launch.py"
"$VENV_ROOT/bin/python" -c \
  'import carla, rclpy, carla_sim_msgs; print("installed Python imports: PASS")'
ros2 launch carla_sim_adapter simulation.launch.py --show-args >/dev/null

printf '全部离线恢复检查通过；可执行 %s/start_simulation.sh。\n' "$PROJECT_ROOT"
