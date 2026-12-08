#!/usr/bin/env bash
set -Eeuo pipefail

# Build and package the production EGO planner runtime.
#
# This script intentionally excludes simulation packages and waypoint_generator.
# The preferred target input is quadrotor_msgs/SetPlanningTarget on
# /planning/set_target. nav_msgs/Path remains available as a compatibility input.
#
# The resulting binaries must run on a computer with the same CPU architecture,
# ROS distribution, Ubuntu/glibc ABI, and compatible system libraries as the
# build computer.

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE_ROOT="${SCRIPT_DIR}"
SOURCE_DIR="${WORKSPACE_ROOT}/src"
MAIN_PACKAGE_XML="${SOURCE_DIR}/planner/plan_manage/package.xml"
BUILD_DIR="${WORKSPACE_ROOT}/build_production"
DEVEL_DIR="${WORKSPACE_ROOT}/devel_production"
DIST_DIR="${WORKSPACE_ROOT}/build_out/deb"
STAGE_ROOT="${WORKSPACE_ROOT}/.deb_production"

ROS_DISTRO_NAME="${ROS_DISTRO:-noetic}"
ROS_SETUP="/opt/ros/${ROS_DISTRO_NAME}/setup.bash"
JOBS="${JOBS:-$(nproc)}"
STRIP_BINARIES="${STRIP_BINARIES:-1}"

PRODUCTION_PACKAGES=(
  ego_planner_msgs
  quadrotor_msgs
  plan_env
  path_searching
  bspline_opt
  traj_utils
  ego_planner
)

die() {
  echo "[ERROR] $*" >&2
  exit 1
}

info() {
  echo "[INFO] $*"
}

require_command() {
  command -v "$1" >/dev/null 2>&1 || die "Required command not found: $1"
}

assert_workspace_path() {
  local candidate
  candidate="$(realpath -m -- "$1")"
  case "${candidate}" in
    "${WORKSPACE_ROOT}"/*) ;;
    *) die "Refusing to modify a path outside the workspace: ${candidate}" ;;
  esac
}

copy_required() {
  local source="$1"
  local destination="$2"
  [[ -e "${source}" ]] || die "Expected build output is missing: ${source}"
  install -D -m 0755 -- "${source}" "${destination}"
}

debian_package_owning_library() {
  local library_path="$1"
  local resolved_path=""
  local candidate=""
  local owner=""

  resolved_path="$(readlink -f -- "${library_path}" 2>/dev/null || true)"
  for candidate in "${library_path}" "${resolved_path}"; do
    [[ -n "${candidate}" ]] || continue
    owner="$(
      dpkg-query -S "${candidate}" 2>/dev/null |
        awk -F': ' 'NR == 1 { print $1 }' || true
    )"
    if [[ -n "${owner}" ]]; then
      echo "${owner}"
      return 0
    fi

    # On usr-merged systems ldd can report /lib while dpkg records /usr/lib.
    if [[ "${candidate}" == /lib/* ]]; then
      owner="$(
        dpkg-query -S "/usr${candidate}" 2>/dev/null |
          awk -F': ' 'NR == 1 { print $1 }' || true
      )"
      if [[ -n "${owner}" ]]; then
        echo "${owner}"
        return 0
      fi
    fi
  done

  if [[ -n "${resolved_path}" ]]; then
    owner="$(
      dpkg-query -S "*/${resolved_path##*/}" 2>/dev/null |
        awk -F': ' 'NR == 1 { print $1 }' || true
    )"
    if [[ -n "${owner}" ]]; then
      echo "${owner}"
      return 0
    fi
  fi

  # Final fallback for distributions whose loader and dpkg paths differ.
  dpkg-query -W -f='${binary:Package}\t${db:Status-Abbrev}\n' \
      'libgoogle-glog*' 2>/dev/null |
    awk '$2 ~ /^ii/ && $1 !~ /-dev(:[^[:space:]]*)?$/ { print $1; exit }'
}

[[ -f "${SOURCE_DIR}/CMakeLists.txt" ]] || die "Run this script from a valid catkin workspace."
[[ -f "${MAIN_PACKAGE_XML}" ]] || die "Main package metadata not found: ${MAIN_PACKAGE_XML}"
[[ -f "${ROS_SETUP}" ]] || die "ROS setup not found: ${ROS_SETUP}"

require_command catkin_make
require_command cmake
require_command dpkg
require_command dpkg-deb
require_command dpkg-query
require_command ldd
require_command realpath
require_command readlink
require_command file
require_command grep
require_command find
require_command install
require_command du
require_command awk
require_command python3

# ROS setup scripts may reference unset variables, so temporarily relax nounset.
set +u
source "${ROS_SETUP}"
set -u

PACKAGE_WHITELIST="$(IFS=';'; echo "${PRODUCTION_PACKAGES[*]}")"
PACKAGE_NAME="ros-${ROS_DISTRO_NAME}-leador-ego-planner"
PACKAGE_VERSION="$(
  python3 -c \
    'import sys, xml.etree.ElementTree as ET; print(ET.parse(sys.argv[1]).getroot().findtext("version", "").strip())' \
    "${MAIN_PACKAGE_XML}"
)"
[[ "${PACKAGE_VERSION}" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || \
  die "Invalid version in ${MAIN_PACKAGE_XML}: ${PACKAGE_VERSION:-<empty>}"
DEB_ARCH="$(dpkg --print-architecture)"
DEB_ROOT="${STAGE_ROOT}/${PACKAGE_NAME}"
PAYLOAD_ROOT="${DEB_ROOT}/opt/ros/${ROS_DISTRO_NAME}"
DEB_PATH="${DIST_DIR}/${PACKAGE_NAME}_${PACKAGE_VERSION}_${DEB_ARCH}.deb"

assert_workspace_path "${BUILD_DIR}"
assert_workspace_path "${DEVEL_DIR}"
assert_workspace_path "${STAGE_ROOT}"
assert_workspace_path "${DIST_DIR}"

info "Cleaning dedicated production build and staging directories."
rm -rf -- "${BUILD_DIR}" "${DEVEL_DIR}" "${STAGE_ROOT}"
mkdir -p -- "${BUILD_DIR}" "${DEVEL_DIR}" "${DIST_DIR}" "${PAYLOAD_ROOT}"

cd -- "${WORKSPACE_ROOT}"
info "Generating quadrotor service/message headers first."
catkin_make \
  --source "${SOURCE_DIR}" \
  --build "${BUILD_DIR}" \
  -DCATKIN_DEVEL_PREFIX="${DEVEL_DIR}" \
  -DCMAKE_BUILD_TYPE=Release \
  -DCATKIN_WHITELIST_PACKAGES="quadrotor_msgs" \
  -j"${JOBS}"

info "Building production packages only: ${PACKAGE_WHITELIST}"
catkin_make \
  --source "${SOURCE_DIR}" \
  --build "${BUILD_DIR}" \
  -DCATKIN_DEVEL_PREFIX="${DEVEL_DIR}" \
  -DCMAKE_BUILD_TYPE=Release \
  -DCATKIN_WHITELIST_PACKAGES="${PACKAGE_WHITELIST}" \
  -j"${JOBS}"

info "Collecting planner executables."
copy_required \
  "${DEVEL_DIR}/lib/ego_planner/ego_planner_node" \
  "${PAYLOAD_ROOT}/lib/ego_planner/ego_planner_node"
copy_required \
  "${DEVEL_DIR}/lib/ego_planner/traj_server" \
  "${PAYLOAD_ROOT}/lib/ego_planner/traj_server"

info "Collecting runtime libraries generated by the whitelisted packages."
mkdir -p -- "${PAYLOAD_ROOT}/lib"
shopt -s nullglob
runtime_libraries=(
  "${DEVEL_DIR}"/lib/*.so
  "${DEVEL_DIR}"/lib/*.so.*
)
(( ${#runtime_libraries[@]} > 0 )) || die "No runtime libraries were produced."
for library in "${runtime_libraries[@]}"; do
  cp -a -- "${library}" "${PAYLOAD_ROOT}/lib/"
done
shopt -u nullglob

info "Collecting generated ROS message runtime files."
for python_dir in "${DEVEL_DIR}"/lib/python*/dist-packages; do
  [[ -d "${python_dir}" ]] || continue
  relative_python_dir="${python_dir#${DEVEL_DIR}/}"
  mkdir -p -- "${PAYLOAD_ROOT}/${relative_python_dir}"
  cp -a -- "${python_dir}/." "${PAYLOAD_ROOT}/${relative_python_dir}/"
done

info "Collecting production launch files and package metadata."
mkdir -p -- "${PAYLOAD_ROOT}/share/ego_planner/launch"
cp -- "${SOURCE_DIR}/planner/plan_manage/package.xml" \
  "${PAYLOAD_ROOT}/share/ego_planner/package.xml"
cp -- "${SOURCE_DIR}/planner/plan_manage/launch/advanced_param.xml" \
  "${PAYLOAD_ROOT}/share/ego_planner/launch/advanced_param.xml"
cp -- "${SOURCE_DIR}/planner/plan_manage/launch/run_with_external_map.launch" \
  "${PAYLOAD_ROOT}/share/ego_planner/launch/run_with_external_map.launch"
mkdir -p -- "${PAYLOAD_ROOT}/share/ego_planner/msg"
cp -- "${SOURCE_DIR}/planner/plan_manage/msg/"*.msg \
  "${PAYLOAD_ROOT}/share/ego_planner/msg/"

mkdir -p -- "${PAYLOAD_ROOT}/share/ego_planner_msgs"
cp -- "${SOURCE_DIR}/uav_simulator/Utils/ego_planner_msgs/package.xml" \
  "${PAYLOAD_ROOT}/share/ego_planner_msgs/package.xml"
mkdir -p -- "${PAYLOAD_ROOT}/share/ego_planner_msgs/msg"
cp -- "${SOURCE_DIR}/uav_simulator/Utils/ego_planner_msgs/msg/"*.msg \
  "${PAYLOAD_ROOT}/share/ego_planner_msgs/msg/"

mkdir -p -- "${PAYLOAD_ROOT}/share/quadrotor_msgs/msg" \
  "${PAYLOAD_ROOT}/share/quadrotor_msgs/srv"
cp -- "${SOURCE_DIR}/uav_simulator/Utils/quadrotor_msgs/package.xml" \
  "${PAYLOAD_ROOT}/share/quadrotor_msgs/package.xml"
cp -- "${SOURCE_DIR}/uav_simulator/Utils/quadrotor_msgs/msg/PositionCommand.msg" \
  "${SOURCE_DIR}/uav_simulator/Utils/quadrotor_msgs/msg/PlanningTaskStatus.msg" \
  "${PAYLOAD_ROOT}/share/quadrotor_msgs/msg/"
cp -- "${SOURCE_DIR}/uav_simulator/Utils/quadrotor_msgs/srv/SetPlanningTarget.srv" \
  "${PAYLOAD_ROOT}/share/quadrotor_msgs/srv/SetPlanningTarget.srv"

for package_spec in \
  "plan_env:${SOURCE_DIR}/planner/plan_env" \
  "path_searching:${SOURCE_DIR}/planner/path_searching" \
  "bspline_opt:${SOURCE_DIR}/planner/bspline_opt" \
  "traj_utils:${SOURCE_DIR}/planner/traj_utils"; do
  package_name="${package_spec%%:*}"
  package_source="${package_spec#*:}"
  mkdir -p -- "${PAYLOAD_ROOT}/share/${package_name}"
  cp -- "${package_source}/package.xml" \
    "${PAYLOAD_ROOT}/share/${package_name}/package.xml"
done

mkdir -p -- "${DEB_ROOT}/usr/bin"
cat > "${DEB_ROOT}/usr/bin/ego-planner-launch" <<LAUNCH_EOF
#!/usr/bin/env bash
set -Eeuo pipefail

ROS_SETUP="/opt/ros/${ROS_DISTRO_NAME}/setup.bash"

[[ -f "\${ROS_SETUP}" ]] || {
  echo "[ERROR] ROS setup not found: \${ROS_SETUP}" >&2
  exit 1
}

set +u
source "\${ROS_SETUP}"
set -u

LOG_DATE="\${EGO_PLANNER_LOG_DATE:-\$(date +%Y%m%d)}"
if [[ ! "\${LOG_DATE}" =~ ^[0-9]{8}$ ]]; then
  echo "[ERROR] Invalid EGO_PLANNER_LOG_DATE: \${LOG_DATE}" >&2
  exit 1
fi

LOG_DIRECTORY="/opt/leador/logs/\${LOG_DATE}/ego_planner"
if ! mkdir -p -- "\${LOG_DIRECTORY}"; then
  echo "[ERROR] Unable to create planner log directory: \${LOG_DIRECTORY}" >&2
  exit 1
fi

# Allocate one log file for this roslaunch invocation. The exclusive create
# prevents simultaneous launcher processes from selecting the same number.
next_log_index=1
for existing_log in "\${LOG_DIRECTORY}"/test*.log; do
  [[ -e "\${existing_log}" ]] || continue
  existing_name="\${existing_log##*/}"
  if [[ "\${existing_name}" =~ ^test([1-9][0-9]*)\.log$ ]]; then
    existing_index="\${BASH_REMATCH[1]}"
    if (( 10#\${existing_index} >= next_log_index )); then
      next_log_index=\$((10#\${existing_index} + 1))
    fi
  fi
done

while true; do
  log_file_name="test\${next_log_index}.log"
  log_file_path="\${LOG_DIRECTORY}/\${log_file_name}"
  if (set -o noclobber; : > "\${log_file_path}") 2>/dev/null; then
    break
  fi
  if [[ ! -e "\${log_file_path}" ]]; then
    echo "[ERROR] Unable to reserve planner log file: \${log_file_path}" >&2
    exit 1
  fi
  next_log_index=\$((next_log_index + 1))
done

export EGO_PLANNER_LOG_DATE="\${LOG_DATE}"
export EGO_PLANNER_LOG_FILE="\${log_file_name}"
echo "[INFO] Planner log: \${log_file_path}"
exec roslaunch ego_planner run_with_external_map.launch "\$@"
LAUNCH_EOF
chmod 0755 -- "${DEB_ROOT}/usr/bin/ego-planner-launch"

if [[ "${STRIP_BINARIES}" == "1" ]] && command -v strip >/dev/null 2>&1; then
  info "Stripping symbols from staged ELF binaries and libraries."
  while IFS= read -r -d '' elf_file; do
    if file --brief -- "${elf_file}" | grep -q 'ELF'; then
      strip --strip-unneeded -- "${elf_file}"
    fi
  done < <(find "${PAYLOAD_ROOT}/lib" -type f -print0)
fi

info "Checking staged executables for unresolved shared libraries."
for executable in \
  "${PAYLOAD_ROOT}/lib/ego_planner/ego_planner_node" \
  "${PAYLOAD_ROOT}/lib/ego_planner/traj_server"; do
  if LD_LIBRARY_PATH="${PAYLOAD_ROOT}/lib${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}" \
      ldd "${executable}" | grep -q 'not found'; then
    LD_LIBRARY_PATH="${PAYLOAD_ROOT}/lib${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}" \
      ldd "${executable}" >&2
    die "Unresolved shared library dependency in ${executable}."
  fi
done

GLOG_LIBRARY_PATH="$(
  LD_LIBRARY_PATH="${PAYLOAD_ROOT}/lib${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}" \
    ldd "${PAYLOAD_ROOT}/lib/ego_planner/ego_planner_node" |
    awk '$1 ~ /^libglog\.so/ { print $3; exit }'
)"
[[ -n "${GLOG_LIBRARY_PATH}" && -f "${GLOG_LIBRARY_PATH}" ]] ||
  die "ego_planner_node is not linked to a resolvable glog runtime library."

if ! GLOG_PACKAGE_OWNER="$(debian_package_owning_library "${GLOG_LIBRARY_PATH}")"; then
  die "Unable to determine the Debian package that owns ${GLOG_LIBRARY_PATH}."
fi
[[ -n "${GLOG_PACKAGE_OWNER}" ]] ||
  die "Unable to determine the glog runtime package."
GLOG_RUNTIME_PACKAGE="${GLOG_PACKAGE_OWNER%:${DEB_ARCH}}"

if find "${DEB_ROOT}" -type f \
    \( -iname '*simulator*' -o -iname '*random_forest*' -o -iname '*mockamap*' \) \
    -print -quit | grep -q .; then
  die "Simulation artifact unexpectedly entered the package."
fi

mkdir -p -- "${DEB_ROOT}/DEBIAN"
INSTALLED_SIZE="$(du -sk -- "${DEB_ROOT}" | awk '{print $1}')"
cat > "${DEB_ROOT}/DEBIAN/control" <<CONTROL_EOF
Package: ${PACKAGE_NAME}
Version: ${PACKAGE_VERSION}
Section: misc
Priority: optional
Architecture: ${DEB_ARCH}
Maintainer: EGO Planner Integration <noreply@localhost>
Installed-Size: ${INSTALLED_SIZE}
Depends: ros-${ROS_DISTRO_NAME}-ros-base, ros-${ROS_DISTRO_NAME}-std-srvs, ros-${ROS_DISTRO_NAME}-pcl-ros, ros-${ROS_DISTRO_NAME}-cv-bridge, ${GLOG_RUNTIME_PACKAGE}
Description: Production EGO planner runtime
 Native EGO planner nodes, libraries, custom messages and external-map launch
 configuration. Simulation nodes and waypoint_generator are not included.
CONTROL_EOF

cat > "${DEB_ROOT}/DEBIAN/postinst" <<POSTINST_EOF
#!/usr/bin/env bash
set -e
rm -f /opt/ego_planner/current
install -d -m 0755 /opt/leador/logs
echo "EGO planner ${PACKAGE_VERSION} installed."
echo "Start with: ego-planner-launch"
POSTINST_EOF
chmod 0755 -- "${DEB_ROOT}/DEBIAN/postinst"

cat > "${DEB_ROOT}/DEBIAN/postrm" <<'POSTRM_EOF'
#!/usr/bin/env bash
set -e
if [[ "${1:-}" == "remove" || "${1:-}" == "purge" ]]; then
  rm -f -- /opt/ego_planner/current
fi
POSTRM_EOF
chmod 0755 -- "${DEB_ROOT}/DEBIAN/postrm"

info "Creating Debian package: ${DEB_PATH}"
DPKG_DEB_HELP="$(dpkg-deb --help 2>&1 || true)"
if [[ "${DPKG_DEB_HELP}" == *"--root-owner-group"* ]]; then
  dpkg-deb --build --root-owner-group "${DEB_ROOT}" "${DEB_PATH}"
elif command -v fakeroot >/dev/null 2>&1; then
  info "dpkg-deb does not support --root-owner-group; using fakeroot."
  fakeroot dpkg-deb --build "${DEB_ROOT}" "${DEB_PATH}"
elif [[ "${EUID}" -eq 0 ]]; then
  info "dpkg-deb does not support --root-owner-group; building as root."
  dpkg-deb --build "${DEB_ROOT}" "${DEB_PATH}"
else
  die "dpkg-deb does not support --root-owner-group. Install fakeroot or upgrade dpkg."
fi
dpkg-deb --info "${DEB_PATH}" >/dev/null
dpkg-deb --contents "${DEB_PATH}" > "${DEB_PATH}.contents.txt"

info "Package complete."
echo "${DEB_PATH}"
