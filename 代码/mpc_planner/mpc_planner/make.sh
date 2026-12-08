#!/bin/bash
set -euo pipefail

ROS_DISTRO="${ROS_DISTRO:-humble}"
PRJ_ROOT_PATH="$(cd "$(dirname "$0")" && pwd)"
for name in lsb_release dpkg xmllint colcon ros2 dpkg-deb fakeroot tar ldd; do
  command -v "${name}" >/dev/null 2>&1 || { echo "Err: missing command: ${name}"; exit 1; }
done

SYSTEM_VERSION="$(lsb_release -cs)"
SYSTEM_ARCH="$(dpkg --print-architecture)"
RUN_PLATFORM="${SYSTEM_VERSION}_${SYSTEM_ARCH}"
PRJ_NAME="$(xmllint --xpath '/package/name/text()' "${PRJ_ROOT_PATH}/package.xml")"
PRJ_VERSION="$(xmllint --xpath '/package/version/text()' "${PRJ_ROOT_PATH}/package.xml")"
PRJ_DESC="$(xmllint --xpath '/package/description/text()' "${PRJ_ROOT_PATH}/package.xml")"
PRJ_NAME_DEB="${PRJ_NAME//_/-}"
if [ -n "${1:-}" ] && [ "$1" != "${PRJ_VERSION}" ]; then
  echo "Err: version mismatch: argument=$1 package.xml=${PRJ_VERSION}"
  exit 1
fi

COLCON_ROOT_PATH=""
probe="${PRJ_ROOT_PATH}"
while [ "${probe}" != "/" ]; do
  probe="$(dirname "${probe}")"
  if [ -d "${probe}/src" ]; then COLCON_ROOT_PATH="${probe}"; break; fi
done
if [ -z "${COLCON_ROOT_PATH}" ]; then
  echo "Err: no enclosing colcon workspace; place this package under <workspace>/src"
  exit 1
fi
[ -f "/opt/ros/${ROS_DISTRO}/setup.bash" ] || {
  echo "Err: /opt/ros/${ROS_DISTRO}/setup.bash does not exist"; exit 1;
}

MPC_SOURCE_ROOT="${PRJ_ROOT_PATH}/vendor/mpc_planner-main"
ROS_TOOLS_SOURCE_ROOT="${PRJ_ROOT_PATH}/vendor/ros_tools-main"
ACADOS_ROOT="${PRJ_ROOT_PATH}/vendor/acados"
for required in \
  "${MPC_SOURCE_ROOT}/mpc_planner/include/mpc_planner/mpc_planner.h" \
  "${ROS_TOOLS_SOURCE_ROOT}/include/ros_tools/logging.h" \
  "${ACADOS_ROOT}/lib/libacados.so"; do
  [ -e "${required}" ] || { echo "Err: missing vendored dependency: ${required}"; exit 1; }
done

echo "Project: ${PRJ_NAME} ${PRJ_VERSION}"
echo "Platform: ${RUN_PLATFORM} ROS=${ROS_DISTRO}"
echo "Workspace: ${COLCON_ROOT_PATH}"
# ROS 2 generated setup scripts may read optional environment variables before
# defining them, which is incompatible with `set -u`. Limit the relaxation to
# environment loading and restore nounset immediately afterwards.
set +u
source "/opt/ros/${ROS_DISTRO}/setup.bash"
for message_package in ld_local_decision_output_msgs ld_planning_msgs ld_decider_msgs; do
  package_setup="${COLCON_ROOT_PATH}/install/${message_package}/share/${message_package}/local_setup.bash"
  if [ -f "${package_setup}" ]; then
    source "${package_setup}"
  fi
done
set -u
for message_package in ld_local_decision_output_msgs ld_planning_msgs ld_decider_msgs; do
  ros2 pkg prefix "${message_package}" >/dev/null 2>&1 || {
    echo "Err: required ROS2 message package is not installed: ${message_package}"; exit 1;
  }
done

BUILD_BASE="${COLCON_ROOT_PATH}/build"
INSTALL_ROOT="${COLCON_ROOT_PATH}/install"
LOG_BASE="${COLCON_ROOT_PATH}/log"
for target in "${BUILD_BASE}/${PRJ_NAME}" "${INSTALL_ROOT}/${PRJ_NAME}" "${LOG_BASE}/${PRJ_NAME}"; do
  case "${target}" in
    "${COLCON_ROOT_PATH}"/*/"${PRJ_NAME}") rm -rf -- "${target}" ;;
    *) echo "Err: refusing to clean unexpected path: ${target}"; exit 1 ;;
  esac
done

cd "${COLCON_ROOT_PATH}"
colcon build --packages-select "${PRJ_NAME}" --parallel-workers 8 \
  --cmake-args -DCMAKE_BUILD_TYPE=Release \
    -DMPC_SOURCE_ROOT="${MPC_SOURCE_ROOT}" \
    -DROS_TOOLS_SOURCE_ROOT="${ROS_TOOLS_SOURCE_ROOT}" \
    -DACADOS_ROOT="${ACADOS_ROOT}" \
  --event-handlers console_direct+

PKG_INSTALL="${INSTALL_ROOT}/${PRJ_NAME}"
if [ -d "${PKG_INSTALL}" ]; then
  NODE_PATH="${PKG_INSTALL}/lib/${PRJ_NAME}/${PRJ_NAME}_node"
  SELECTOR_PATH="${PKG_INSTALL}/lib/${PRJ_NAME}/planner_output_selector_node"
else
  NODE_PATH="${INSTALL_ROOT}/lib/${PRJ_NAME}/${PRJ_NAME}_node"
  SELECTOR_PATH="${INSTALL_ROOT}/lib/${PRJ_NAME}/planner_output_selector_node"
fi
[ -x "${NODE_PATH}" ] || { echo "Err: node executable was not generated: ${NODE_PATH}"; exit 1; }
[ -x "${SELECTOR_PATH}" ] || { echo "Err: selector executable was not generated: ${SELECTOR_PATH}"; exit 1; }
export LD_LIBRARY_PATH="${PKG_INSTALL}/lib:${INSTALL_ROOT}/lib:${ACADOS_ROOT}/lib:${LD_LIBRARY_PATH:-}"
for runtime_file in "${NODE_PATH}" "${SELECTOR_PATH}" \
  "${lib_source:-${INSTALL_ROOT}/lib}/libmpc_planner_core.so"; do
  # lib_source is finalized below for packaging; resolve the colcon layout here.
  if [ ! -e "${runtime_file}" ] && [ -e "${PKG_INSTALL}/lib/$(basename "${runtime_file}")" ]; then
    runtime_file="${PKG_INSTALL}/lib/$(basename "${runtime_file}")"
  fi
  [ -e "${runtime_file}" ] || { echo "Err: runtime file missing: ${runtime_file}"; exit 1; }
  if ldd "${runtime_file}" | grep -q 'not found'; then
    ldd "${runtime_file}"
    echo "Err: runtime file has unresolved shared-library dependencies: ${runtime_file}"
    exit 1
  fi
done

DEB_TMP="${PRJ_ROOT_PATH}/deb_tmp"
rm -rf -- "${DEB_TMP}"
TARGET_PREFIX="${DEB_TMP}/opt/ros/${ROS_DISTRO}"
mkdir -p "${DEB_TMP}/DEBIAN" "${TARGET_PREFIX}/lib/${PRJ_NAME}"
cp -a "${NODE_PATH}" "${TARGET_PREFIX}/lib/${PRJ_NAME}/"
cp -a "${SELECTOR_PATH}" "${TARGET_PREFIX}/lib/${PRJ_NAME}/"
share_source="${INSTALL_ROOT}/share/${PRJ_NAME}"
[ -d "${share_source}" ] || share_source="${PKG_INSTALL}/share/${PRJ_NAME}"
mkdir -p "${TARGET_PREFIX}/share"
cp -a "${share_source}" "${TARGET_PREFIX}/share/"

# get_package_share_directory() and `ros2 pkg` resolve packages through this
# resource marker; copying share/<package> alone is not sufficient.
ament_index_source="${INSTALL_ROOT}/share/ament_index/resource_index/packages/${PRJ_NAME}"
[ -e "${ament_index_source}" ] || \
  ament_index_source="${PKG_INSTALL}/share/ament_index/resource_index/packages/${PRJ_NAME}"
[ -e "${ament_index_source}" ] || {
  echo "Err: ament package index is missing: ${ament_index_source}"; exit 1;
}
mkdir -p "${TARGET_PREFIX}/share/ament_index/resource_index/packages"
cp -a "${ament_index_source}" \
  "${TARGET_PREFIX}/share/ament_index/resource_index/packages/${PRJ_NAME}"

lib_source="${INSTALL_ROOT}/lib"
[ -d "${PKG_INSTALL}/lib" ] && lib_source="${PKG_INSTALL}/lib"
mkdir -p "${TARGET_PREFIX}/lib"
for lib_name in libmpc_planner_core.so libacados_ocp_solver_Solver.so; do
  [ -e "${lib_source}/${lib_name}" ] || {
    echo "Err: runtime library missing from install space: ${lib_source}/${lib_name}"; exit 1;
  }
  cp -a "${lib_source}/${lib_name}" "${TARGET_PREFIX}/lib/"
done

# Keep every versioned acados-family runtime name.  The linker consumes the
# unversioned .so at build time, while the ELF SONAME can require e.g.
# libblasfeo.so.0 at runtime.
for library_family in libacados.so libblasfeo.so libhpipm.so; do
  found_family=false
  for runtime_library in "${lib_source}/${library_family}"*; do
    [ -e "${runtime_library}" ] || continue
    cp -a "${runtime_library}" "${TARGET_PREFIX}/lib/"
    found_family=true
  done
  ${found_family} || {
    echo "Err: runtime library family missing from install space: ${lib_source}/${library_family}*"; exit 1;
  }
done

export LD_LIBRARY_PATH="${TARGET_PREFIX}/lib:${LD_LIBRARY_PATH}"
for runtime_library in "${TARGET_PREFIX}/lib/"*.so*; do
  if ldd "${runtime_library}" | grep -q 'not found'; then
    ldd "${runtime_library}"
    echo "Err: packaged library has unresolved dependencies: ${runtime_library}"
    exit 1
  fi
done

cp -a "${PRJ_ROOT_PATH}/debian/." "${DEB_TMP}/DEBIAN/"
# dpkg-deb rejects a package control directory with mode 0777.  Some build
# containers run with umask 000, so do not rely on mkdir's inherited mode.
chmod 0755 "${DEB_TMP}/DEBIAN"
find "${DEB_TMP}/DEBIAN" -type f -exec chmod 0644 {} +
# Debian maintainer scripts, when present, must remain executable.
for maintainer_script in preinst postinst prerm postrm config; do
  if [ -f "${DEB_TMP}/DEBIAN/${maintainer_script}" ]; then
    chmod 0755 "${DEB_TMP}/DEBIAN/${maintainer_script}"
  fi
done
DEB_SIZE="$(du -s -b "${DEB_TMP}" | awk '{print $1}')"
sed -i "s/__ARCHITECTURE__/${SYSTEM_ARCH}/g; s/__PRJ_NAME__/ros-${ROS_DISTRO}-leador-${PRJ_NAME_DEB}/g; s/__PRJ_VERSION__/${PRJ_VERSION}/g; s/__DEB_SIZE__/${DEB_SIZE}/g; s/__PRJ_DESC__/${PRJ_DESC}/g" "${DEB_TMP}/DEBIAN/control"

DEB_NAME="ros-${ROS_DISTRO}-leador-${PRJ_NAME_DEB}-${PRJ_VERSION}_${RUN_PLATFORM}.deb"
DEB_OUT="${COLCON_ROOT_PATH}/build_out/debs"
mkdir -p "${DEB_OUT}"
fakeroot dpkg-deb -b "${DEB_TMP}" "${DEB_OUT}/${DEB_NAME}"
rm -rf -- "${DEB_TMP}"

SRC_OUT="${COLCON_ROOT_PATH}/build_out/pkg_release"
SRC_NAME="${PRJ_NAME}_${PRJ_VERSION}.tar.gz"
mkdir -p "${SRC_OUT}"
tar zcf "${SRC_OUT}/${SRC_NAME}" --exclude=.git --exclude=deb_tmp \
  --exclude=build --exclude=install --exclude=log --exclude='*.deb' \
  -C "${PRJ_ROOT_PATH}" .

echo "Info: DEB=${DEB_OUT}/${DEB_NAME}"
echo "Info: SRC=${SRC_OUT}/${SRC_NAME}"
