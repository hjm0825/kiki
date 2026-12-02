#!/bin/bash
set -e
set -o pipefail

### get and set parameter
# ROS2 distro: allow env override, default humble
if [ -z "${ROS_DISTRO:-}" ]; then
  ROS_DISTRO="humble"
fi

# 1. 自动获取系统版本(如 Ubuntu 22.04 对应 jammy)
if ! command -v lsb_release &> /dev/null; then
    echo "Err: lsb-release 未安装,无法获取系统版本!"
    exit 1
fi
SYSTEM_VERSION=$(lsb_release -cs)

# 2. 自动获取系统架构(如 ARM64 对应 arm64)
if ! command -v dpkg &> /dev/null; then
    echo "Err: dpkg 未安装,无法获取系统架构!"
    exit 1
fi
SYSTEM_ARCH=$(dpkg --print-architecture)

# 3. 组合运行平台标识
RUN_PLATFORM="${SYSTEM_VERSION}_${SYSTEM_ARCH}"

# ROS2: install space (no devel in ament)
INSTALL_TYPE=install

# 获取脚本所在目录(确保脚本在包根目录执行)
PRJ_ROOT_PATH="$(cd "$(dirname "$0")" && pwd)"

# 从package.xml提取项目名(去空格)
if ! command -v xmllint &> /dev/null; then
    echo "Err: xmllint 未安装,无法解析package.xml!"
    exit 1
fi

PRJ_NAME=$(xmllint --xpath "/package/name/text()" "${PRJ_ROOT_PATH}/package.xml" 2>/dev/null | sed 's/^ *\| *$//g')
if [ -z "${PRJ_NAME}" ]; then
    echo "Err: 无法从package.xml提取项目名!"
    exit 1
fi

# DEB包名替换下划线(Debian规范不允许下划线)
PRJ_NAME_DEB=${PRJ_NAME//'_'/'-'}

# 从package.xml提取项目版本(去空格)
PRJ_VERSION=$(xmllint --xpath "/package/version/text()" "${PRJ_ROOT_PATH}/package.xml" 2>/dev/null | sed 's/^ *\| *$//g')
if [ -z "${PRJ_VERSION}" ]; then
    echo "Err: 无法从package.xml提取版本号!"
    exit 1
fi

# 从package.xml提取项目描述(去空格)
PRJ_DESC=$(xmllint --xpath "/package/description/text()" "${PRJ_ROOT_PATH}/package.xml" 2>/dev/null | sed 's/^ *\| *$//g')

# 查找Colcon工作空间根目录(向上遍历直到找到src目录)
cd "${PRJ_ROOT_PATH}"
COLCON_ROOT_PATH=""
while true; do
    cd ..
    cur_dir=$(pwd)
    if [ -d "${cur_dir}/src" ]; then
        COLCON_ROOT_PATH="${cur_dir}"
        break
    fi
    if [ "${cur_dir}" = "/" ]; then
        echo "Err: 未找到Colcon工作空间根目录(需包含src文件夹)!"
        exit 1
    fi
done
cd "${PRJ_ROOT_PATH}"  # 回到项目根目录


### 版本检查函数
function version_check() {
    local input_version="$1"
    if [ -z "${input_version}" ]; then
        echo "Info: 未传入版本参数,自动使用package.xml中的版本:${PRJ_VERSION}"
        return 0
    fi
    if [ "${input_version}" != "${PRJ_VERSION}" ]; then
        echo "Err: 版本不匹配!传入版本:${input_version},package.xml版本:${PRJ_VERSION}"
        exit 1
    fi
    echo "Info: 版本检查通过:${input_version}"
}


### ROS2 Colcon构建函数（修复版）
function ros2_colcon_build() {
    echo "Info: Colcon工作空间根目录:${COLCON_ROOT_PATH}"
    cd "${COLCON_ROOT_PATH}"

    # 加载ROS2环境
    if [ ! -f "/opt/ros/${ROS_DISTRO}/setup.bash" ]; then
        echo "Err: ROS ${ROS_DISTRO}环境未找到(/opt/ros/${ROS_DISTRO}/setup.bash不存在)!"
        exit 1
    fi
    source "/opt/ros/${ROS_DISTRO}/setup.bash"
    
    # 如果工作空间的install目录存在，也source一下
    if [ -f "${COLCON_ROOT_PATH}/install/setup.bash" ]; then
        source "${COLCON_ROOT_PATH}/install/setup.bash"
    fi

    # 修复：只清理当前包的构建产物，不清理整个工作空间
    echo "Info: 清理${PRJ_NAME}构建产物..."
    rm -rf "${COLCON_ROOT_PATH}/build/${PRJ_NAME}" 2>/dev/null || true
    rm -rf "${COLCON_ROOT_PATH}/install/${PRJ_NAME}" 2>/dev/null || true
    rm -rf "${COLCON_ROOT_PATH}/log/${PRJ_NAME}" 2>/dev/null || true

    # 构建指定包
    echo "Info: 构建${PRJ_NAME}(-j8线程)..."
    colcon build \
        --packages-select "${PRJ_NAME}" \
        --parallel-workers 8 \
        --cmake-args -DCMAKE_BUILD_TYPE=Release \
        --event-handlers console_direct+

    if [ $? -ne 0 ]; then
        echo "Err: Colcon构建失败!"
        exit 1
    fi
}


### DEB包文件准备函数(ROS2 install-space)
function prepare_files() {
    cd "${PRJ_ROOT_PATH}"
    local deb_tmp_dir="${PRJ_ROOT_PATH}/deb_tmp"

    # 清理旧临时目录
    if [ -d "${deb_tmp_dir}" ]; then
        rm -rf "${deb_tmp_dir}"
    fi
    mkdir -p "${deb_tmp_dir}/DEBIAN"

    local install_dir="${COLCON_ROOT_PATH}/${INSTALL_TYPE}"
    if [ ! -d "${install_dir}" ]; then
        echo "Err: install目录不存在:${install_dir} (请先成功colcon build)"
        exit 1
    fi

    # 目标安装前缀
    local target_prefix="${deb_tmp_dir}/opt/ros/${ROS_DISTRO}"
    mkdir -p "${target_prefix}"

    # --------
    # 1) ament index 资源
    # --------
    local ament_index_src=""
    if [ -d "${install_dir}/share/ament_index" ]; then
        ament_index_src="${install_dir}/share/ament_index"
    elif [ -d "${install_dir}/${PRJ_NAME}/share/ament_index" ]; then
        ament_index_src="${install_dir}/${PRJ_NAME}/share/ament_index"
    fi

    if [ -n "${ament_index_src}" ]; then
        mkdir -p "${target_prefix}/share"
        cp -r "${ament_index_src}" "${target_prefix}/share/"
    fi

    # --------
    # 2) share 目录
    # --------
    local share_src=""
    if [ -d "${install_dir}/share/${PRJ_NAME}/" ]; then
        share_src="${install_dir}/share/${PRJ_NAME}/"
    elif [ -d "${install_dir}/${PRJ_NAME}/share/${PRJ_NAME}/" ]; then
        share_src="${install_dir}/${PRJ_NAME}/share/${PRJ_NAME}/"
    fi

    if [ -n "${share_src}" ]; then
        mkdir -p "${target_prefix}/share/"
        cp -r "${share_src}" "${target_prefix}/share/"
    fi

    # --------
    # 3) include 目录
    # --------
    local include_src=""
    if [ -d "${install_dir}/include/${PRJ_NAME}/" ]; then
        include_src="${install_dir}/include/${PRJ_NAME}/"
    elif [ -d "${install_dir}/${PRJ_NAME}/include/${PRJ_NAME}/" ]; then
        include_src="${install_dir}/${PRJ_NAME}/include/${PRJ_NAME}/"
    fi

    if [ -n "${include_src}" ]; then
        mkdir -p "${target_prefix}/include/"
        cp -r "${include_src}" "${target_prefix}/include/"
    fi

    # --------
    # 4) lib: 可执行文件/库文件
    # --------
    mkdir -p "${target_prefix}/lib/"

    local libexec_src=""
    if [ -d "${install_dir}/lib/${PRJ_NAME}/" ]; then
        libexec_src="${install_dir}/lib/${PRJ_NAME}/"
    elif [ -d "${install_dir}/${PRJ_NAME}/lib/${PRJ_NAME}/" ]; then
        libexec_src="${install_dir}/${PRJ_NAME}/lib/${PRJ_NAME}/"
    fi
    if [ -n "${libexec_src}" ]; then
        cp -r "${libexec_src}" "${target_prefix}/lib/" 2>/dev/null || true
    fi

    # 库文件（包含普通库及ROSIDL自动生成的类型支持库）
    local libdir_merge="${install_dir}/lib"
    local libdir_pkg="${install_dir}/${PRJ_NAME}/lib"

    for cand_libdir in "${libdir_merge}" "${libdir_pkg}"; do
        for f in "${cand_libdir}/lib${PRJ_NAME}.so" \
                 "${cand_libdir}/lib${PRJ_NAME}.so."* \
                 "${cand_libdir}/lib${PRJ_NAME}.a" \
                 "${cand_libdir}/lib${PRJ_NAME}__rosidl_"*.so \
                 "${cand_libdir}/lib${PRJ_NAME}__rosidl_"*.so.*; do
            if [ -e "$f" ]; then
                echo "Info: 复制库文件: $f -> ${target_prefix}/lib/"
                cp -a "$f" "${target_prefix}/lib/"
            fi
        done
    done

    # --------
    # 5) pkgconfig
    # --------
    if [ -f "${install_dir}/lib/pkgconfig/${PRJ_NAME}.pc" ]; then
        mkdir -p "${target_prefix}/lib/pkgconfig"
        cp "${install_dir}/lib/pkgconfig/${PRJ_NAME}.pc" "${target_prefix}/lib/pkgconfig/"
    fi

    # --------
    # 6) Python
    # --------
    if [ -d "${install_dir}/lib/python3" ]; then
        mkdir -p "${target_prefix}/lib/"
        cp -r "${install_dir}/lib/python3" "${target_prefix}/lib/" 2>/dev/null || true
    fi

    if [ -d "${install_dir}/${PRJ_NAME}/lib/python3" ]; then
        mkdir -p "${target_prefix}/lib/"
        cp -r "${install_dir}/${PRJ_NAME}/lib/python3" "${target_prefix}/lib/" 2>/dev/null || true
    fi

    # isolated-install下ROSIDL Python模块通常位于当前包前缀中。
    if [ -d "${install_dir}/${PRJ_NAME}/local" ]; then
        cp -r "${install_dir}/${PRJ_NAME}/local" "${target_prefix}/" 2>/dev/null || true
    fi

    # 消息包发布完整性检查，避免生成缺少头文件或类型支持库的无效DEB。
    if ! find "${target_prefix}/include" -type f -name "local_decision_frame_msg.hpp" -print -quit 2>/dev/null | grep -q .; then
        echo "Err: DEB暂存目录缺少ROSIDL C++消息头文件!"
        exit 1
    fi
    if ! find "${target_prefix}/lib" -maxdepth 1 -type f \
          -name "lib${PRJ_NAME}__rosidl_typesupport_cpp.so*" -print -quit 2>/dev/null | grep -q .; then
        echo "Err: DEB暂存目录缺少ROSIDL C++类型支持库!"
        exit 1
    fi

    # --------
    # 7) 把 package.xml 复制到 share
    # --------
    mkdir -p "${target_prefix}/share/${PRJ_NAME}/"
    cp "${PRJ_ROOT_PATH}/package.xml" "${target_prefix}/share/${PRJ_NAME}/"

    local local_folders=(msg launch config action srv service params scripts templates cfg data rviz rviz_cfg include)
    for folder in "${local_folders[@]}"; do
        if [ -d "${PRJ_ROOT_PATH}/${folder}" ]; then
            cp -r "${PRJ_ROOT_PATH}/${folder}" "${target_prefix}/share/${PRJ_NAME}/"
        fi
    done

    # --------
    # 8) 路径替换
    # --------
    if [ -d "${target_prefix}/share/${PRJ_NAME}/cmake" ]; then
        local cmake_files
        cmake_files=$(ls "${target_prefix}/share/${PRJ_NAME}/cmake/" 2>/dev/null || true)
        for cmake_file in ${cmake_files}; do
            sed -i "s:${PRJ_ROOT_PATH}:/opt/ros/${ROS_DISTRO}/share/${PRJ_NAME}:g" \
              "${target_prefix}/share/${PRJ_NAME}/cmake/${cmake_file}" 2>/dev/null || true
            # isolated-install前缀必须优先替换，否则会错误保留包名子目录。
            sed -i "s:${install_dir}/${PRJ_NAME}:/opt/ros/${ROS_DISTRO}:g" \
              "${target_prefix}/share/${PRJ_NAME}/cmake/${cmake_file}" 2>/dev/null || true
            sed -i "s:${install_dir}:/opt/ros/${ROS_DISTRO}:g" \
              "${target_prefix}/share/${PRJ_NAME}/cmake/${cmake_file}" 2>/dev/null || true
        done
    fi
    
    if [ -f "${target_prefix}/lib/pkgconfig/${PRJ_NAME}.pc" ]; then
        sed -i "s:${install_dir}/${PRJ_NAME}:/opt/ros/${ROS_DISTRO}:g" \
          "${target_prefix}/lib/pkgconfig/${PRJ_NAME}.pc" 2>/dev/null || true
        sed -i "s:${install_dir}:/opt/ros/${ROS_DISTRO}:g" \
          "${target_prefix}/lib/pkgconfig/${PRJ_NAME}.pc" 2>/dev/null || true
    fi

    # --------
    # 9) 生成DEBIAN/control文件
    # --------
    if [ ! -d "${PRJ_ROOT_PATH}/debian" ]; then
        echo "Err: debian目录不存在(需包含control模板)!"
        exit 1
    fi
    cp -r "${PRJ_ROOT_PATH}/debian/"* "${deb_tmp_dir}/DEBIAN/"

    local deb_size
    deb_size=$(du -s -b "${deb_tmp_dir}" | awk '{print $1}')

    sed -i "s/__ARCHITECTURE__/${SYSTEM_ARCH}/g" "${deb_tmp_dir}/DEBIAN/control"
    sed -i "s/__PRJ_NAME__/ros-${ROS_DISTRO}-leador-${PRJ_NAME_DEB}/g" "${deb_tmp_dir}/DEBIAN/control"
    sed -i "s/__PRJ_VERSION__/${PRJ_VERSION}/g" "${deb_tmp_dir}/DEBIAN/control"
    sed -i "s/__DEB_SIZE__/${deb_size}/g" "${deb_tmp_dir}/DEBIAN/control"
    sed -i "s/__PRJ_DESC__/${PRJ_DESC}/g" "${deb_tmp_dir}/DEBIAN/control"
}


### DEB包构建与清理函数
function release_deb() {
    cd "${PRJ_ROOT_PATH}"
    local deb_name="ros-${ROS_DISTRO}-leador-${PRJ_NAME_DEB}-${PRJ_VERSION}_${RUN_PLATFORM}.deb"

    echo "Info: 构建DEB包:${deb_name}"
    if ! command -v dpkg-deb &> /dev/null; then
        echo "Err: dpkg-deb 未安装,无法构建DEB包!"
        exit 1
    fi
    if ! command -v fakeroot &> /dev/null; then
        echo "Err: fakeroot 未安装,无法构建DEB包!"
        exit 1
    fi

    fakeroot dpkg-deb -b deb_tmp "${deb_name}"
    if [ $? -ne 0 ]; then
        echo "Err: DEB包构建失败!"
        exit 1
    fi

    local deb_out_dir="${COLCON_ROOT_PATH}/build_out/debs/"
    mkdir -p "${deb_out_dir}"
    mv "${deb_name}" "${deb_out_dir}/"
    echo "Info: DEB包已保存到:${deb_out_dir}/${deb_name}"

    rm -rf "${PRJ_ROOT_PATH}/deb_tmp"
}


### 源码压缩函数
function release_src() {
    cd "${PRJ_ROOT_PATH}"
    local src_tar_name="${PRJ_NAME}_${PRJ_VERSION}.tar.gz"

    echo "Info: 压缩源码包:${src_tar_name}"
    tar zcf "${src_tar_name}" --exclude=".git" --exclude="deb_tmp" --exclude="*.deb" *
    if [ $? -ne 0 ]; then
        echo "Err: 源码包压缩失败!"
        exit 1
    fi

    local src_out_dir="${COLCON_ROOT_PATH}/build_out/pkg_release/"
    mkdir -p "${src_out_dir}"
    mv "${src_tar_name}" "${src_out_dir}/"
    echo "Info: 源码包已保存到:${src_out_dir}/${src_tar_name}"
}


### 主执行流程
echo "======================================"
echo "项目名:${PRJ_NAME}"
echo "版本号:${PRJ_VERSION}"
echo "ROS_DISTRO:${ROS_DISTRO}"
echo "运行平台:${RUN_PLATFORM}"
echo "Colcon工作空间:${COLCON_ROOT_PATH}"
echo "======================================"

# 1. 版本检查
version_check "$1"
# 2. 构建ROS2包
ros2_colcon_build
# 3. 准备DEB包文件
prepare_files
# 4. 构建DEB包
release_deb
# 5. 压缩源码
release_src

echo "Info: 构建完成!"
exit 0
