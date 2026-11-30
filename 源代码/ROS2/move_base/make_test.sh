#!/bin/bash

### get and set parameter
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

# 获取脚本所在目录(确保脚本在包根目录执行)
PRJ_ROOT_PATH=$(cd $(dirname $0); pwd)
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
    # 遍历到根目录仍未找到,报错退出
    if [ "${cur_dir}" = "/" ]; then
        echo "Err: 未找到colcon工作空间根目录(需包含src文件夹)!"
        exit 1
    fi
done
cd "${PRJ_ROOT_PATH}"  # 回到项目根目录


### 版本检查函数(优化参数处理)
function version_check() {
    local input_version="$1"
    # 1. 检查参数是否为空(为空则用package.xml的版本)
    if [ -z "${input_version}" ]; then
        echo "Info: 未传入版本参数,自动使用package.xml中的版本:${PRJ_VERSION}"
        return 0  # 无参数时跳过检查(默认匹配)
    fi
    # 2. 比较输入版本与package.xml版本
    if [ "${input_version}" != "${PRJ_VERSION}" ]; then
        echo "Err: 版本不匹配!传入版本:${input_version},package.xml版本:${PRJ_VERSION}"
        exit 1
    fi
    echo "Info: 版本检查通过:${input_version}"
}


### Colcon构建函数
function ros_colcon_build() {
    echo "Info: Colcon工作空间根目录:${COLCON_WS_PATH}"
    cd "${COLCON_WS_PATH}"

    # 加载ROS2环境
    if [ ! -f "/opt/ros/${ROS_DISTRO}/setup.bash" ]; then
        echo "Err: ROS2 ${ROS_DISTRO}环境未找到(/opt/ros/${ROS_DISTRO}/setup.bash不存在)!"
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

    # 构建指定包(--packages-select 只构建目标包)
    echo "Info: 构建${PRJ_NAME}(并行线程数8)..."
    colcon build --packages-select "${PRJ_NAME}" \
        --parallel-workers 8 \
        --cmake-args -DCMAKE_BUILD_TYPE=Release
    if [ $? -ne 0 ]; then
        echo "Err: Colcon构建失败!"
        exit 1
    fi
}


### DEB包文件准备函数(适配ROS2 install目录结构)
function prepare_files() {
    cd "${PRJ_ROOT_PATH}"
    local deb_tmp_dir="${PRJ_ROOT_PATH}/deb_tmp"

    # 清理旧临时目录
    if [ -d "${deb_tmp_dir}" ]; then
        rm -rf "${deb_tmp_dir}"
    fi
    mkdir -p "${deb_tmp_dir}/DEBIAN"

    # ROS2 colcon构建产物在install目录下,按包名独立存放
    local install_dir="${COLCON_WS_PATH}/install/${PRJ_NAME}"
    if [ ! -d "${install_dir}" ]; then
        echo "Err: install目录不存在:${install_dir},请先构建!"
        exit 1
    fi

    # 将整个install/<PKG_NAME>目录复制到目标ROS路径
    local ros_prefix="${deb_tmp_dir}/opt/ros/${ROS_DISTRO}"
    mkdir -p "${ros_prefix}"

    # 1. 复制lib目录(可执行文件、库文件)
    if [ -d "${install_dir}/lib" ]; then
        cp -r "${install_dir}/lib" "${ros_prefix}/"
    fi

    # 2. 复制share目录(ament索引、cmake配置、launch、config等)
    if [ -d "${install_dir}/share" ]; then
        cp -r "${install_dir}/share" "${ros_prefix}/"
        # 替换CMake/ament文件中的工作空间路径为系统ROS路径
        find "${ros_prefix}/share/${PRJ_NAME}" -name "*.cmake" -o -name "*.dsv" -o -name "*.sh" 2>/dev/null | while read f; do
            sed -i "s:${install_dir}:/opt/ros/${ROS_DISTRO}:g" "$f"
            sed -i "s:${COLCON_WS_PATH}/install:/opt/ros/${ROS_DISTRO}:g" "$f"
        done
    fi

    # 3. 复制头文件(若有)
    if [ -d "${install_dir}/include" ]; then
        cp -r "${install_dir}/include" "${ros_prefix}/"
    fi

    # 4. 复制Python绑定(若有,ROS2路径为lib/pythonX.Y/site-packages)
    local py_site_dir=$(find "${install_dir}/lib" -type d -name "site-packages" 2>/dev/null | head -1)
    if [ -n "${py_site_dir}" ] && [ -d "${py_site_dir}/${PRJ_NAME}" ]; then
        local py_rel_path=${py_site_dir#${install_dir}/}
        mkdir -p "${ros_prefix}/${py_rel_path}"
        cp -r "${py_site_dir}/${PRJ_NAME}" "${ros_prefix}/${py_rel_path}/"
    fi

    # 生成DEBIAN/control文件(替换占位符)
    if [ ! -d "${PRJ_ROOT_PATH}/debian" ]; then
        echo "Err: debian目录不存在(需包含control模板)!"
        exit 1
    fi
    cp -r "${PRJ_ROOT_PATH}/debian/"* "${deb_tmp_dir}/DEBIAN/"
    # 计算DEB包大小(单位:字节)
    local deb_size=$(du -s -b "${deb_tmp_dir}" | awk '{print $1}')
    # 替换control文件中的占位符
    sed -i "s/__ARCHITECTURE__/${SYSTEM_ARCH}/g" "${deb_tmp_dir}/DEBIAN/control"
    sed -i "s/__PRJ_NAME__/ros-${ROS_DISTRO}-leador-${PRJ_NAME_DEB}/g" "${deb_tmp_dir}/DEBIAN/control"
    sed -i "s/__PRJ_VERSION__/${PRJ_VERSION}/g" "${deb_tmp_dir}/DEBIAN/control"
    sed -i "s/__DEB_SIZE__/${deb_size}/g" "${deb_tmp_dir}/DEBIAN/control"
    sed -i "s/__PRJ_DESC__/${PRJ_DESC}/g" "${deb_tmp_dir}/DEBIAN/control"

    # 执行额外复制脚本(若有)
    if [ -f "${PRJ_ROOT_PATH}/copy_extra.sh" ]; then
        echo "Info: 执行额外复制脚本 copy_extra.sh..."
        source "${PRJ_ROOT_PATH}/copy_extra.sh"
    fi
}


### DEB包构建与清理函数
function release_deb() {
    cd "${PRJ_ROOT_PATH}"
    local deb_name="ros-${ROS_DISTRO}-leador-${PRJ_NAME_DEB}-${PRJ_VERSION}_${RUN_PLATFORM}.deb"

    # 构建DEB包(fakeroot确保权限正确)
    echo "Info: 构建DEB包:${deb_name}"
    if ! command -v dpkg-deb &> /dev/null; then
        echo "Err: dpkg-deb 未安装,无法构建DEB包!"
        exit 1
    fi
    fakeroot dpkg-deb -b deb_tmp "${deb_name}"
    if [ $? -ne 0 ]; then
        echo "Err: DEB包构建失败!"
        exit 1
    fi

    # 移动DEB包到输出目录
    local deb_out_dir="${COLCON_WS_PATH}/build_out/debs/"
    mkdir -p "${deb_out_dir}"
    mv "${deb_name}" "${deb_out_dir}/"
    echo "Info: DEB包已保存到:${deb_out_dir}/${deb_name}"

    # 清理临时目录
    rm -rf "${PRJ_ROOT_PATH}/deb_tmp"
}


### 源码压缩函数
function release_src() {
    cd "${PRJ_ROOT_PATH}"
    local src_tar_name="${PRJ_NAME}_${PRJ_VERSION}.tar.gz"

    # 压缩源码(排除.git和临时文件)
    echo "Info: 压缩源码包:${src_tar_name}"
    tar zcf "${src_tar_name}" --exclude=".git" --exclude="deb_tmp" --exclude="*.deb" *
    if [ $? -ne 0 ]; then
        echo "Err: 源码包压缩失败!"
        exit 1
    fi

    # 移动源码包到输出目录
    local src_out_dir="${COLCON_WS_PATH}/build_out/pkg_release/"
    mkdir -p "${src_out_dir}"
    mv "${src_tar_name}" "${src_out_dir}/"
    echo "Info: 源码包已保存到:${src_out_dir}/${src_tar_name}"
}


### 生成lcov覆盖率报告函数
function generate_lcov_report() {
    cd "${COLCON_WS_PATH}"

    # 检查是否安装了lcov
    if ! command -v lcov &> /dev/null; then
        echo "Warning: lcov 未安装，跳过覆盖率报告生成"
        echo "Info: 可以使用 'sudo apt install lcov' 安装 lcov"
        return 0
    fi

    echo "Info: 开始生成代码覆盖率报告..."

    # 加载ROS环境
    source /opt/ros/${ROS_DISTRO}/setup.bash
    source "${COLCON_WS_PATH}/install/setup.bash"

    # 检查是否有现有的覆盖率数据文件
    if [ -n "$(find "build/${PRJ_NAME}" -name "*.gcda" 2>/dev/null)" ]; then
        echo "Info: 发现现有的覆盖率数据文件，跳过测试运行"
    else
        # 运行测试
        echo "Info: 运行测试以生成覆盖率数据..."
        colcon test --packages-select "${PRJ_NAME}" --event-handlers console_direct+
        local test_result=$?
    fi

    # 生成lcov报告
    echo "Info: 生成lcov覆盖率报告..."
    lcov --capture --directory "build/${PRJ_NAME}" --output-file "coverage.info" --rc lcov_branch_coverage=1
    if [ $? -ne 0 ]; then
        echo "Warning: lcov数据收集失败"
        return 0
    fi

    # 生成HTML报告
    genhtml coverage.info --output-directory lcov_html --rc genhtml_branch_coverage=1
    if [ $? -ne 0 ]; then
        echo "Warning: HTML报告生成失败"
        return 0
    fi

    # 移动报告到输出目录
    local lcov_out_dir="${COLCON_WS_PATH}/build_out/lcov/"
    mkdir -p "${lcov_out_dir}"
    mv coverage.info lcov_html "${lcov_out_dir}/"
    echo "Info: lcov覆盖率报告已保存到:${lcov_out_dir}"

    if [ "${test_result:-0}" -eq 0 ]; then
        echo "Info: 测试通过，覆盖率报告生成完成"
    else
        echo "Warning: 测试失败，但覆盖率报告已生成"
    fi
}


### 主执行流程
echo "======================================"
echo "项目名:${PRJ_NAME}"
echo "版本号:${PRJ_VERSION}"
echo "运行平台:${RUN_PLATFORM}"
echo "Colcon工作空间:${COLCON_WS_PATH}"
echo "======================================"

# 1. 版本检查(支持传参或默认)
version_check "$1"
# 2. 构建ROS2包
ros_colcon_build
# 3. 准备DEB包文件
prepare_files
# 4. 构建DEB包
release_deb
# 5. 压缩源码
release_src
# 6. 生成lcov覆盖率报告
# generate_lcov_report

echo "Info: 构建完成!"
exit 0
