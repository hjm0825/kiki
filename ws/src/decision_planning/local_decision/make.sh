#!/bin/bash

### 获取并设置参数
if ! command -v lsb_release &> /dev/null; then
    echo "Err: lsb-release 未安装,无法获取系统版本!"
    exit 1
fi
SYSTEM_VERSION=$(lsb_release -cs)
if ! command -v dpkg &> /dev/null; then
    echo "Err: dpkg 未安装,无法获取系统架构!"
    exit 1
fi
SYSTEM_ARCH=$(dpkg --print-architecture)
RUN_PLATFORM="${SYSTEM_VERSION}_${SYSTEM_ARCH}"

PRJ_ROOT_PATH=$(cd $(dirname $0); pwd)
if ! command -v xmllint &> /dev/null; then
    echo "Err: xmllint 未安装,无法解析package.xml!"
    exit 1
fi
PRJ_NAME=$(xmllint --xpath "/package/name/text()" "${PRJ_ROOT_PATH}/package.xml" 2>/dev/null | sed 's/^ *\| *$//g')
if [ -z "${PRJ_NAME}" ]; then
    echo "Err: 无法从package.xml提取项目名!"
    exit 1
fi
PRJ_NAME_DEB=${PRJ_NAME//'_'/'-'}
PRJ_VERSION=$(xmllint --xpath "/package/version/text()" "${PRJ_ROOT_PATH}/package.xml" 2>/dev/null | sed 's/^ *\| *$//g')
if [ -z "${PRJ_VERSION}" ]; then
    echo "Err: 无法从package.xml提取版本号!"
    exit 1
fi
PRJ_DESC=$(xmllint --xpath "/package/description/text()" "${PRJ_ROOT_PATH}/package.xml" 2>/dev/null | sed 's/^ *\| *$//g')

# 查找colcon工作空间根目录(向上遍历直到找到src目录)
cd "${PRJ_ROOT_PATH}"
COLCON_WS_PATH=""
while true; do
    cd ..
    cur_dir=$(pwd)
    if [ -d "${cur_dir}/src" ]; then
        COLCON_WS_PATH="${cur_dir}"
        break
    fi
    if [ "${cur_dir}" = "/" ]; then
        echo "Err: 未找到colcon工作空间根目录(需包含src文件夹)!"
        exit 1
    fi
done
cd "${PRJ_ROOT_PATH}"

ROS_DISTRO="${ROS_DISTRO:-humble}"
# 输入消息运行时依赖：兼容项目 leador 命名与标准 ROS Debian 命名，现场可覆盖此变量。
DYNAMIC_DECISION_MSG_DEPS="${DYNAMIC_DECISION_MSG_DEPS:-ros-${ROS_DISTRO}-leador-ld-planning-msgs | ros-${ROS_DISTRO}-ld-planning-msgs, ros-${ROS_DISTRO}-leador-perception-fuse-msgs | ros-${ROS_DISTRO}-perception-fuse-msgs}"
BUILD_TYPE="${BUILD_TYPE:-Release}"
BUILD_JOBS="${BUILD_JOBS:-8}"

# 上游依赖包(需先于本包构建) — 留空则跳过上游msgs编译验证
UPSTREAM_PACKAGES=""

### 版本检查函数
function version_check() {
    local input_version="$1"
    if [ -z "${input_version}" ]; then
        echo "Info: 使用package.xml版本: ${PRJ_VERSION}"
        return 0
    fi
    if [ "${input_version}" != "${PRJ_VERSION}" ]; then
        echo "Err: 版本不匹配!传入:${input_version},package.xml:${PRJ_VERSION}"
        exit 1
    fi
    echo "Info: 版本检查通过: ${input_version}"
}

### Colcon构建函数
function ros_colcon_build() {
    echo "Info: Colcon工作空间根目录: ${COLCON_WS_PATH}"
    cd "${COLCON_WS_PATH}"

    # 加载ROS2环境
    if [ ! -f "/opt/ros/${ROS_DISTRO}/setup.bash" ]; then
        echo "Err: ROS2 ${ROS_DISTRO}环境未找到!"
        exit 1
    fi
    source /opt/ros/${ROS_DISTRO}/setup.bash

    # 加载本地工作空间已有的install环境(解决包间依赖)
    if [ -f "${COLCON_WS_PATH}/install/setup.bash" ]; then
        source "${COLCON_WS_PATH}/install/setup.bash"
    fi

    # 清理指定包的构建产物
    echo "Info: 清理${PRJ_NAME}构建产物..."
    rm -rf "${COLCON_WS_PATH}/build/${PRJ_NAME}" "${COLCON_WS_PATH}/install/${PRJ_NAME}"

    # 构建本包
    echo "Info: 构建 ${PRJ_NAME} (并行线程数${BUILD_JOBS})..."
    colcon build --packages-select "${PRJ_NAME}" \
        --parallel-workers "${BUILD_JOBS}" \
        --cmake-args -DCMAKE_BUILD_TYPE="${BUILD_TYPE}"
    if [ $? -ne 0 ]; then
        echo "Err: Colcon构建失败!"
        exit 1
    fi
}

### DEB包文件准备函数(适配ROS2 install目录结构)
function prepare_files() {
    cd "${PRJ_ROOT_PATH}"
    local deb_tmp_dir="${PRJ_ROOT_PATH}/deb_tmp"

    if [ -d "${deb_tmp_dir}" ]; then
        rm -rf "${deb_tmp_dir}"
    fi
    mkdir -p "${deb_tmp_dir}/DEBIAN"

    # ROS2 colcon构建产物在 install/<PKG_NAME> 目录下
    local install_dir="${COLCON_WS_PATH}/install/${PRJ_NAME}"
    if [ ! -d "${install_dir}" ]; then
        echo "Err: install目录不存在: ${install_dir},请先构建!"
        exit 1
    fi

    local ros_prefix="${deb_tmp_dir}/opt/ros/${ROS_DISTRO}"
    mkdir -p "${ros_prefix}"

    # 1. 复制lib目录(可执行文件、库文件)
    if [ -d "${install_dir}/lib" ]; then
        cp -r "${install_dir}/lib" "${ros_prefix}/"
    fi

    # 2. 复制share目录(ament索引、cmake配置、launch、config等)
    if [ -d "${install_dir}/share" ]; then
        cp -r "${install_dir}/share" "${ros_prefix}/"
        find "${ros_prefix}/share/${PRJ_NAME}" -name "*.cmake" -o -name "*.dsv" -o -name "*.sh" 2>/dev/null | while read f; do
            sed -i "s:${install_dir}:/opt/ros/${ROS_DISTRO}:g" "$f"
            sed -i "s:${COLCON_WS_PATH}/install:/opt/ros/${ROS_DISTRO}:g" "$f"
        done
    fi

    # 3. 复制头文件
    if [ -d "${install_dir}/include" ]; then
        cp -r "${install_dir}/include" "${ros_prefix}/"
    fi

    # 生成DEBIAN/control文件
    local deb_size=$(du -s -b "${deb_tmp_dir}" | awk '{print $1}')
    cat > "${deb_tmp_dir}/DEBIAN/control" <<EOF
Package: ros-${ROS_DISTRO}-leador-${PRJ_NAME_DEB}
Version: ${PRJ_VERSION}
Section: libs
Priority: optional
Architecture: ${SYSTEM_ARCH}
Maintainer: Leador Planning Team
Installed-Size: ${deb_size}
Depends: ros-${ROS_DISTRO}-rclcpp, ros-${ROS_DISTRO}-tf2, ros-${ROS_DISTRO}-tf2-ros, ros-${ROS_DISTRO}-geometry-msgs, ros-${ROS_DISTRO}-nav-msgs, ros-${ROS_DISTRO}-visualization-msgs, ros-${ROS_DISTRO}-std-msgs, ros-${ROS_DISTRO}-leador-ld-local-decision-output-msgs, ${DYNAMIC_DECISION_MSG_DEPS}
Description: ${PRJ_DESC:-Local decision framework for local behavior decision and planning.}
EOF

    cat > "${deb_tmp_dir}/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
ldconfig
exit 0
EOF
    cat > "${deb_tmp_dir}/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
ldconfig
exit 0
EOF
    chmod 0755 "${deb_tmp_dir}/DEBIAN/postinst" "${deb_tmp_dir}/DEBIAN/postrm"
}

### DEB包构建与清理函数
function release_deb() {
    cd "${PRJ_ROOT_PATH}"
    local deb_name="ros-${ROS_DISTRO}-leador-${PRJ_NAME_DEB}-${PRJ_VERSION}_${RUN_PLATFORM}.deb"

    echo "Info: 构建DEB包: ${deb_name}"
    if ! command -v dpkg-deb &> /dev/null; then
        echo "Err: dpkg-deb 未安装!"
        exit 1
    fi
    fakeroot dpkg-deb -b deb_tmp "${deb_name}"
    if [ $? -ne 0 ]; then
        echo "Err: DEB包构建失败!"
        exit 1
    fi

    local deb_out_dir="${COLCON_WS_PATH}/build_out/debs/"
    mkdir -p "${deb_out_dir}"
    mv "${deb_name}" "${deb_out_dir}/"
    echo "Info: DEB包已保存到: ${deb_out_dir}/${deb_name}"

    rm -rf "${PRJ_ROOT_PATH}/deb_tmp"
}

### 源码压缩函数
function release_src() {
    cd "${PRJ_ROOT_PATH}"
    local src_tar_name="${PRJ_NAME}_${PRJ_VERSION}.tar.gz"

    echo "Info: 压缩源码包: ${src_tar_name}"
    tar zcf "${src_tar_name}" --exclude=".git" --exclude="deb_tmp" --exclude="*.deb" *
    if [ $? -ne 0 ]; then
        echo "Err: 源码包压缩失败!"
        exit 1
    fi

    local src_out_dir="${COLCON_WS_PATH}/build_out/pkg_release/"
    mkdir -p "${src_out_dir}"
    mv "${src_tar_name}" "${src_out_dir}/"
    echo "Info: 源码包已保存到: ${src_out_dir}/${src_tar_name}"
}

### 主执行流程
echo "======================================"
echo "项目名: ${PRJ_NAME}"
echo "版本号: ${PRJ_VERSION}"
echo "运行平台: ${RUN_PLATFORM}"
echo "Colcon工作空间: ${COLCON_WS_PATH}"
echo "上游依赖: ${UPSTREAM_PACKAGES}"
echo "======================================"

version_check "$1"
ros_colcon_build
prepare_files
release_deb
release_src

echo "Info: 构建完成!"
exit 0
