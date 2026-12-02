#!/usr/bin/env bash
set -Eeuo pipefail

# Build and package the MPC planner Catkin packages into one ROS Debian package.
#
# Default:
#   ./make.sh
#
# Other modes:
#   ./make.sh build
#   ./make.sh deb
#   ./make.sh clean
#   ./make.sh help
#
# Optional environment variables:
#   ROS_DISTRO=noetic
#   BUILD_TYPE=Release
#   BUILD_JOBS=8
#   PACKAGE_VERSION=1.0.0
#   DEB_PACKAGE_NAME=ros-noetic-leador-mpc-planner
#   INCLUDE_ADAPTER=0
#   CLEAN_BEFORE_BUILD=1

readonly SCRIPT_DIR="$(
  cd -- "$(dirname -- "${BASH_SOURCE[0]}")" >/dev/null 2>&1
  pwd
)"

# Do not mark ROS_DISTRO readonly. ROS setup.bash assigns this variable while
# loading the environment, even when it already contains the same value.
ROS_DISTRO="${ROS_DISTRO:-noetic}"
readonly BUILD_TYPE="${BUILD_TYPE:-Release}"
readonly BUILD_JOBS="${BUILD_JOBS:-8}"
readonly INCLUDE_ADAPTER="${INCLUDE_ADAPTER:-0}"
readonly CLEAN_BEFORE_BUILD="${CLEAN_BEFORE_BUILD:-1}"
readonly ROS_PREFIX="/opt/ros/${ROS_DISTRO}"
readonly ROS_SETUP="${ROS_PREFIX}/setup.bash"

readonly CORE_PACKAGES=(
  mpc_planner_types
  mpc_planner_util
  mpc_planner_solver
  mpc_planner_modules
  mpc_planner
)

readonly CORE_HEADER_DIRS=(
  mpc_planner
  mpc_planner_types
  mpc_planner_util
  mpc_planner_solver
  mpc_planner_modules
  ros_tools
)

readonly CORE_SHARE_DIRS=(
  mpc_planner
  mpc_planner_types
  mpc_planner_util
  mpc_planner_solver
  mpc_planner_modules
  ros_tools
)

color_info="\033[32m"
color_warn="\033[33m"
color_error="\033[31m"
color_reset="\033[0m"

info() {
  printf "${color_info}[INFO]${color_reset} %s\n" "$*"
}

warn() {
  printf "${color_warn}[WARN]${color_reset} %s\n" "$*" >&2
}

die() {
  printf "${color_error}[ERROR]${color_reset} %s\n" "$*" >&2
  exit 1
}

on_error() {
  local exit_code=$?
  printf "${color_error}[ERROR]${color_reset} command failed at line %s: %s\n" \
    "${BASH_LINENO[0]}" "${BASH_COMMAND}" >&2
  exit "${exit_code}"
}
trap on_error ERR

usage() {
  cat <<'EOF'
Usage:
  ./make.sh [all|build|deb|clean|help]

Commands:
  all     Configure install mode, build packages, validate and create the deb.
          This is the default command.
  build   Configure install mode and build packages only.
  deb     Package an existing install space without rebuilding.
  clean   Clean only the MPC packages and remove packaging output.
  help    Show this help.

Environment variables:
  ROS_DISTRO            ROS distribution. Default: noetic
  BUILD_TYPE            CMake build type. Default: Release
  BUILD_JOBS            Parallel build jobs. Default: 8
  PACKAGE_VERSION       Override version from mpc_planner/package.xml
  DEB_PACKAGE_NAME      Override Debian package name
  INCLUDE_ADAPTER       Include mpc_decision_adapter when set to 1
  CLEAN_BEFORE_BUILD    Clean MPC packages before building. Default: 1
EOF
}

require_command() {
  command -v "$1" >/dev/null 2>&1 ||
    die "required command not found: $1"
}

find_workspace() {
  local current="${SCRIPT_DIR}"
  while [[ "${current}" != "/" ]]; do
    if [[ -d "${current}/src" &&
          "${SCRIPT_DIR}" == "${current}/src/"* ]]; then
      printf "%s" "${current}"
      return 0
    fi
    current="$(dirname -- "${current}")"
  done
  return 1
}

WORKSPACE="$(find_workspace)" ||
  die "cannot find Catkin workspace above ${SCRIPT_DIR}"
readonly WORKSPACE
readonly INSTALL_SPACE="${WORKSPACE}/install"
readonly OUTPUT_DIR="${WORKSPACE}/build_out/debs"
readonly STAGING_ROOT="${WORKSPACE}/build_out/deb_staging"
readonly PACKAGE_XML="${SCRIPT_DIR}/mpc_planner/package.xml"

[[ -f "${PACKAGE_XML}" ]] ||
  die "missing package metadata: ${PACKAGE_XML}"

xml_tag() {
  local tag="$1"
  sed -n "s:.*<${tag}>\\(.*\\)</${tag}>.*:\\1:p" "${PACKAGE_XML}" |
    head -n 1 |
    sed 's/^[[:space:]]*//;s/[[:space:]]*$//'
}

readonly SOURCE_VERSION="$(xml_tag version)"
if [[ "${SOURCE_VERSION}" == "0.0.0" ]]; then
  readonly DEFAULT_PACKAGE_VERSION="1.0.0"
else
  readonly DEFAULT_PACKAGE_VERSION="${SOURCE_VERSION}"
fi
readonly PACKAGE_VERSION="${PACKAGE_VERSION:-${DEFAULT_PACKAGE_VERSION}}"
readonly PACKAGE_DESCRIPTION="$(
  xml_tag description | tr '\n' ' ' | sed 's/[[:space:]][[:space:]]*/ /g'
)"
readonly DEB_ARCH="$(dpkg --print-architecture)"
readonly DEB_PACKAGE_NAME="${DEB_PACKAGE_NAME:-ros-${ROS_DISTRO}-leador-mpc-planner}"
readonly DEB_FILE="${OUTPUT_DIR}/${DEB_PACKAGE_NAME}_${PACKAGE_VERSION}_${DEB_ARCH}.deb"
readonly STAGE="${STAGING_ROOT}/${DEB_PACKAGE_NAME}_${PACKAGE_VERSION}_${DEB_ARCH}"

build_packages=("${CORE_PACKAGES[@]}")
share_dirs=("${CORE_SHARE_DIRS[@]}")
if [[ "${INCLUDE_ADAPTER}" == "1" ]]; then
  build_packages+=(mpc_decision_adapter)
  share_dirs+=(mpc_decision_adapter)
fi

safe_remove_tree() {
  local target="$1"
  [[ -n "${target}" ]] || die "refusing to remove an empty path"
  case "${target}" in
    "${WORKSPACE}/build_out/"*|"${WORKSPACE}/build/"*|"${WORKSPACE}/devel/"*)
      rm -rf -- "${target}"
      ;;
    *)
      die "refusing to remove path outside workspace build output: ${target}"
      ;;
  esac
}

load_ros() {
  [[ -f "${ROS_SETUP}" ]] ||
    die "ROS setup not found: ${ROS_SETUP}"
  # shellcheck disable=SC1090
  source "${ROS_SETUP}"
}

validate_sources() {
  local bad_files
  bad_files="$(
    grep -RIl --include='*.h' --include='*.hpp' --include='*.c' \
      --include='*.cpp' --include='*.py' '^%TSD-Header-' \
      "${SCRIPT_DIR}" || true
  )"
  if [[ -n "${bad_files}" ]]; then
    printf "%s\n" "${bad_files}" >&2
    die "encrypted TSD source files detected; restore plain-text sources first"
  fi

  grep -q '^delta:' \
    "${SCRIPT_DIR}/mpc_planner_solver/config/model_map.yaml" ||
    die "solver model is not the validated delta-state model"
  grep -q '^num parameters: 91$' \
    "${SCRIPT_DIR}/mpc_planner_solver/config/parameter_map.yaml" ||
    die "solver parameter map is not the validated 91-parameter map"
  grep -q '^npar: 91$' \
    "${SCRIPT_DIR}/mpc_planner_solver/config/solver_settings.yaml" ||
    die "solver settings do not use npar=91"
}

configure_workspace() {
  info "configuring Catkin install workspace: ${WORKSPACE}"
  catkin config \
    --install \
    --install-space "${INSTALL_SPACE}" \
    --cmake-args "-DCMAKE_BUILD_TYPE=${BUILD_TYPE}"
}

clean_packages() {
  info "cleaning MPC packages"
  catkin clean "${build_packages[@]}" -y || true
}

build_project() {
  load_ros
  validate_sources
  require_command catkin
  configure_workspace

  if [[ "${CLEAN_BEFORE_BUILD}" == "1" ]]; then
    clean_packages
  fi

  info "building packages: ${build_packages[*]}"
  catkin build "${build_packages[@]}" \
    --force-cmake \
    --jobs "${BUILD_JOBS}" \
    --cmake-args "-DCMAKE_BUILD_TYPE=${BUILD_TYPE}"

  [[ -f "${INSTALL_SPACE}/lib/libmpc_planner.so" ]] ||
    die "build succeeded but libmpc_planner.so is missing from install space"
}

copy_required_file() {
  local source="$1"
  local destination_dir="$2"
  [[ -e "${source}" ]] || die "required install artifact missing: ${source}"
  mkdir -p -- "${destination_dir}"
  cp -a -- "${source}" "${destination_dir}/"
}

copy_optional_glob() {
  local destination_dir="$1"
  shift
  local pattern
  local found=0
  mkdir -p -- "${destination_dir}"
  shopt -s nullglob
  for pattern in "$@"; do
    local files=( ${pattern} )
    if (( ${#files[@]} > 0 )); then
      cp -a -- "${files[@]}" "${destination_dir}/"
      found=1
    fi
  done
  shopt -u nullglob
  if (( found == 1 )); then
    return 0
  fi
  return 1
}

rewrite_install_prefix() {
  local old_prefix="$1"
  local new_prefix="$2"
  local file
  while IFS= read -r -d '' file; do
    if grep -Iq . "${file}"; then
      sed -i "s#${old_prefix}#${new_prefix}#g" "${file}"
    fi
  done < <(
    find "${STAGE}${ROS_PREFIX}" -type f \
      \( -name '*.cmake' -o -name '*.pc' -o -name '*.sh' \) -print0
  )
}

validate_staged_libraries() {
  local staged_lib="${STAGE}${ROS_PREFIX}/lib"
  local library
  local missing=0

  while IFS= read -r -d '' library; do
    info "checking runtime dependencies: $(basename -- "${library}")"
    if LD_LIBRARY_PATH="${staged_lib}:${LD_LIBRARY_PATH:-}" \
      ldd "${library}" | grep -q 'not found'; then
      LD_LIBRARY_PATH="${staged_lib}:${LD_LIBRARY_PATH:-}" \
        ldd "${library}" | grep 'not found' >&2 || true
      missing=1
    fi
  done < <(
    find "${staged_lib}" -maxdepth 1 -type f -name '*.so*' -print0
  )

  (( missing == 0 )) ||
    die "one or more packaged libraries have unresolved runtime dependencies"
}

bundle_numerical_runtime_dependencies() {
  local staged_lib="${STAGE}${ROS_PREFIX}/lib"
  local round library dependency basename real_dependency real_basename

  # Generated acados solvers normally resolve these from a developer
  # installation under /usr/local. Bundle that numerical runtime closure so
  # the deb works on a clean target with the same CPU architecture.
  for round in 1 2 3; do
    local copied=0
    while IFS= read -r -d '' library; do
      while IFS= read -r dependency; do
        [[ -n "${dependency}" && -e "${dependency}" ]] || continue
        basename="$(basename -- "${dependency}")"
        case "${basename}" in
          libacados.so*|libhpipm.so*|libblasfeo.so*)
            real_dependency="$(readlink -f -- "${dependency}")"
            real_basename="$(basename -- "${real_dependency}")"
            if [[ ! -e "${staged_lib}/${real_basename}" ]]; then
              cp -a -- "${real_dependency}" "${staged_lib}/"
              copied=1
            fi
            if [[ "${basename}" != "${real_basename}" &&
                  ! -e "${staged_lib}/${basename}" ]]; then
              ln -s "${real_basename}" "${staged_lib}/${basename}"
              copied=1
            fi
            ;;
        esac
      done < <(
        LD_LIBRARY_PATH="${staged_lib}:${INSTALL_SPACE}/lib:${LD_LIBRARY_PATH:-}" \
          ldd "${library}" |
          awk '/=> \// {print $3}'
      )
    done < <(
      find "${staged_lib}" -maxdepth 1 -type f -name '*.so*' -print0
    )
    (( copied == 0 )) && break
  done
}

prepare_deb_tree() {
  validate_sources
  require_command dpkg-deb
  require_command ldd

  [[ -d "${INSTALL_SPACE}" ]] ||
    die "install space does not exist: ${INSTALL_SPACE}; run ./make.sh build first"
  [[ -f "${INSTALL_SPACE}/lib/libmpc_planner.so" ]] ||
    die "installed libmpc_planner.so not found; run ./make.sh build first"

  safe_remove_tree "${STAGE}"
  mkdir -p \
    "${STAGE}/DEBIAN" \
    "${STAGE}${ROS_PREFIX}/include" \
    "${STAGE}${ROS_PREFIX}/lib" \
    "${STAGE}${ROS_PREFIX}/share"

  local header_dir
  for header_dir in "${CORE_HEADER_DIRS[@]}"; do
    copy_required_file \
      "${INSTALL_SPACE}/include/${header_dir}" \
      "${STAGE}${ROS_PREFIX}/include"
  done

  local share_dir
  for share_dir in "${share_dirs[@]}"; do
    copy_required_file \
      "${INSTALL_SPACE}/share/${share_dir}" \
      "${STAGE}${ROS_PREFIX}/share"
  done

  copy_optional_glob "${STAGE}${ROS_PREFIX}/lib" \
    "${INSTALL_SPACE}/lib/libmpc_planner.so"* \
    "${INSTALL_SPACE}/lib/libmpc_planner_types.so"* \
    "${INSTALL_SPACE}/lib/libmpc_planner_util.so"* \
    "${INSTALL_SPACE}/lib/libmpc_planner_solver.so"* \
    "${INSTALL_SPACE}/lib/libmpc_planner_modules.so"* \
    "${INSTALL_SPACE}/lib/libros_tools.so"* \
    "${INSTALL_SPACE}/lib/libacados_ocp_solver_Solver.so"* ||
    die "no MPC runtime libraries were copied"

  if [[ "${INCLUDE_ADAPTER}" == "1" ]]; then
    copy_required_file \
      "${INSTALL_SPACE}/lib/mpc_decision_adapter" \
      "${STAGE}${ROS_PREFIX}/lib"
  fi

  if [[ -d "${INSTALL_SPACE}/lib/pkgconfig" ]]; then
    mkdir -p "${STAGE}${ROS_PREFIX}/lib/pkgconfig"
    shopt -s nullglob
    local pc_files=(
      "${INSTALL_SPACE}/lib/pkgconfig/mpc_planner"*.pc
    )
    if (( ${#pc_files[@]} > 0 )); then
      cp -a -- "${pc_files[@]}" "${STAGE}${ROS_PREFIX}/lib/pkgconfig/"
    fi
    shopt -u nullglob
  fi

  rewrite_install_prefix "${INSTALL_SPACE}" "${ROS_PREFIX}"
  bundle_numerical_runtime_dependencies
  validate_staged_libraries
}

write_debian_metadata() {
  local installed_kib
  installed_kib="$(du -sk "${STAGE}" | awk '{print $1}')"

  cat >"${STAGE}/DEBIAN/control" <<EOF
Package: ${DEB_PACKAGE_NAME}
Version: ${PACKAGE_VERSION}
Section: libs
Priority: optional
Architecture: ${DEB_ARCH}
Maintainer: Leador Planning Team
Installed-Size: ${installed_kib}
Depends: ros-${ROS_DISTRO}-roscpp, libyaml-cpp0.6, libeigen3-dev
Description: ${PACKAGE_DESCRIPTION:-Leador MPC local planner}
 Runtime libraries, public headers, generated acados solver and Catkin
 package metadata for the Leador MPC local planner.
EOF

  cat >"${STAGE}/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
ldconfig
exit 0
EOF

  cat >"${STAGE}/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
ldconfig
exit 0
EOF

  chmod 0755 \
    "${STAGE}/DEBIAN/postinst" \
    "${STAGE}/DEBIAN/postrm"

  cat >"${STAGE}${ROS_PREFIX}/share/mpc_planner/build_info.txt" <<EOF
Package: ${DEB_PACKAGE_NAME}
Version: ${PACKAGE_VERSION}
Architecture: ${DEB_ARCH}
ROS-Distro: ${ROS_DISTRO}
Build-Type: ${BUILD_TYPE}
Solver-Model: delta
Solver-Parameters: 91
Build-Time-UTC: $(date -u '+%Y-%m-%dT%H:%M:%SZ')
EOF
}

build_deb() {
  prepare_deb_tree
  write_debian_metadata
  mkdir -p -- "${OUTPUT_DIR}"
  rm -f -- "${DEB_FILE}"

  info "building Debian package"
  dpkg-deb --build --root-owner-group "${STAGE}" "${DEB_FILE}"

  dpkg-deb --info "${DEB_FILE}" >/dev/null
  dpkg-deb --contents "${DEB_FILE}" >/dev/null

  info "deb created: ${DEB_FILE}"
  info "sha256: $(sha256sum "${DEB_FILE}" | awk '{print $1}')"
}

clean_all() {
  load_ros
  require_command catkin
  clean_packages
  [[ -d "${STAGING_ROOT}" ]] && safe_remove_tree "${STAGING_ROOT}"
  [[ -d "${OUTPUT_DIR}" ]] && safe_remove_tree "${OUTPUT_DIR}"
  info "clean completed"
}

main() {
  local command="${1:-all}"

  require_command sed
  require_command grep
  require_command dpkg

  info "workspace: ${WORKSPACE}"
  info "source: ${SCRIPT_DIR}"
  info "ROS: ${ROS_DISTRO}"
  info "version: ${PACKAGE_VERSION}"
  info "architecture: ${DEB_ARCH}"

  case "${command}" in
    all)
      build_project
      build_deb
      ;;
    build)
      build_project
      ;;
    deb)
      load_ros
      build_deb
      ;;
    clean)
      clean_all
      ;;
    help|-h|--help)
      usage
      ;;
    *)
      usage
      die "unknown command: ${command}"
      ;;
  esac
}

main "$@"
