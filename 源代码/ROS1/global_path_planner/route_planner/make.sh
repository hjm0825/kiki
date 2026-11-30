#!/bin/bash

### get and set parameter
# 1. 自动获取系统版本(如 Ubuntu 20.04 对应 focal)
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

# 构建类型(默认devel,可扩展为install)
INSTALL_TYPE=devel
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

# 查找Catkin工作空间根目录(向上遍历直到找到src目录)
cd "${PRJ_ROOT_PATH}"
CATKIN_ROOT_PATH=""
while true; do
    cd ..
    cur_dir=$(pwd)
    if [ -d "${cur_dir}/src" ]; then
        CATKIN_ROOT_PATH="${cur_dir}"
        break
    fi
    # 遍历到根目录仍未找到,报错退出
    if [ "${cur_dir}" = "/" ]; then
        echo "Err: 未找到Catkin工作空间根目录(需包含src文件夹)!"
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


### Catkin构建函数(保留原逻辑,增加错误捕获)
function ros_catkin_make() {
    echo "Info: Catkin工作空间根目录:${CATKIN_ROOT_PATH}"
    cd "${CATKIN_ROOT_PATH}"
    
    # 加载ROS环境(兼容模式)
    if [ ! -f "/opt/ros/${ROS_DISTRO}/setup.bash" ]; then
        echo "Err: ROS ${ROS_DISTRO}环境未找到(/opt/ros/${ROS_DISTRO}/setup.bash不存在)!"
        exit 1
    fi
    source /opt/ros/${ROS_DISTRO}/setup.bash
    
    # 清理并构建指定包(避免构建整个工作空间)
    echo "Info: 清理${PRJ_NAME}构建产物..."
    catkin_make -DCATKIN_WHITELIST_PACKAGES="${PRJ_NAME}" clean
    if [ $? -ne 0 ]; then
        echo "Err: Catkin清理失败!"
        exit 1
    fi
    
    echo "Info: 构建${PRJ_NAME}(-j8线程)..."
    catkin_make -DCATKIN_WHITELIST_PACKAGES="${PRJ_NAME}" -j8 -l8
    if [ $? -ne 0 ]; then
        echo "Err: Catkin构建失败!"
        exit 1
    fi
}


### DEB包文件准备函数(保留原逻辑,优化路径安全性)
function prepare_files() {
    cd "${PRJ_ROOT_PATH}"
    local deb_tmp_dir="${PRJ_ROOT_PATH}/deb_tmp"
    
    # 清理旧临时目录
    if [ -d "${deb_tmp_dir}" ]; then
        rm -rf "${deb_tmp_dir}"
    fi
    mkdir -p "${deb_tmp_dir}/DEBIAN"
    
    # 复制ROS构建产物(devel目录)
    local devel_dir="${CATKIN_ROOT_PATH}/${INSTALL_TYPE}"
    # 1. 复制pkgconfig文件
    if [ -f "${devel_dir}/lib/pkgconfig/${PRJ_NAME}.pc" ]; then
        mkdir -p "${deb_tmp_dir}/opt/ros/${ROS_DISTRO}/lib/pkgconfig"
        cp "${devel_dir}/lib/pkgconfig/${PRJ_NAME}.pc" "${deb_tmp_dir}/opt/ros/${ROS_DISTRO}/lib/pkgconfig/"
        # 替换路径(工作空间路径→系统ROS路径)
        sed -i "s:${devel_dir}:/opt/ros/${ROS_DISTRO}:g" "${deb_tmp_dir}/opt/ros/${ROS_DISTRO}/lib/pkgconfig/${PRJ_NAME}.pc"
    fi
    
    # 2. 复制share目录(CMake配置、launch等)
    if [ -d "${devel_dir}/share/${PRJ_NAME}/" ]; then
        mkdir -p "${deb_tmp_dir}/opt/ros/${ROS_DISTRO}/share/"
        cp -r "${devel_dir}/share/${PRJ_NAME}/" "${deb_tmp_dir}/opt/ros/${ROS_DISTRO}/share/"
        # 替换CMake文件中的路径
        local cmake_files=$(ls "${deb_tmp_dir}/opt/ros/${ROS_DISTRO}/share/${PRJ_NAME}/cmake/" 2>/dev/null)
        for cmake_file in ${cmake_files}; do
            sed -i "s:${PRJ_ROOT_PATH}:/opt/ros/${ROS_DISTRO}/share/${PRJ_NAME}:g" "${deb_tmp_dir}/opt/ros/${ROS_DISTRO}/share/${PRJ_NAME}/cmake/${cmake_file}"
            sed -i "s:${devel_dir}:/opt/ros/${ROS_DISTRO}:g" "${deb_tmp_dir}/opt/ros/${ROS_DISTRO}/share/${PRJ_NAME}/cmake/${cmake_file}"
        done
    fi
    
    # 3. 复制头文件(若有)
    if [ -d "${devel_dir}/include/${PRJ_NAME}/" ]; then
        mkdir -p "${deb_tmp_dir}/opt/ros/${ROS_DISTRO}/include/"
        cp -r "${devel_dir}/include/${PRJ_NAME}/" "${deb_tmp_dir}/opt/ros/${ROS_DISTRO}/include/"
    fi
    
    # 4. 复制Python绑定(若有)
    if [ -d "${devel_dir}/lib/python3/dist-packages/${PRJ_NAME}/" ]; then
        mkdir -p "${deb_tmp_dir}/opt/ros/${ROS_DISTRO}/lib/python3/dist-packages/"
        cp -r "${devel_dir}/lib/python3/dist-packages/${PRJ_NAME}/" "${deb_tmp_dir}/opt/ros/${ROS_DISTRO}/lib/python3/dist-packages/"
    fi
    
    # 5. 复制可执行文件
    if [ -d "${devel_dir}/lib/${PRJ_NAME}/" ]; then
        mkdir -p "${deb_tmp_dir}/opt/ros/${ROS_DISTRO}/lib/"
        cp -r "${devel_dir}/lib/${PRJ_NAME}/" "${deb_tmp_dir}/opt/ros/${ROS_DISTRO}/lib/" 2>/dev/null
    fi
    
    # 复制项目源文件(package.xml、launch、config等)
    mkdir -p "${deb_tmp_dir}/opt/ros/${ROS_DISTRO}/share/${PRJ_NAME}/"
    cp "${PRJ_ROOT_PATH}/package.xml" "${deb_tmp_dir}/opt/ros/${ROS_DISTRO}/share/${PRJ_NAME}/"
    # 复制常用目录(msg/launch/config等,忽略不存在的目录)
    local local_folders=(msg launch config action service params scripts templates cfg data rviz rviz_cfg include)
    for folder in "${local_folders[@]}"; do
        if [ -d "${PRJ_ROOT_PATH}/${folder}" ]; then
            cp -r "${PRJ_ROOT_PATH}/${folder}" "${deb_tmp_dir}/opt/ros/${ROS_DISTRO}/share/${PRJ_NAME}/"
        fi
    done
    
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


### DEB包构建与清理函数(保留原逻辑)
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
    local deb_out_dir="${CATKIN_ROOT_PATH}/build_out/debs/"
    mkdir -p "${deb_out_dir}"
    mv "${deb_name}" "${deb_out_dir}/"
    echo "Info: DEB包已保存到:${deb_out_dir}/${deb_name}"
    
    # 清理临时目录
    rm -rf "${PRJ_ROOT_PATH}/deb_tmp"
}


### 源码压缩函数(保留原逻辑)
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
    local src_out_dir="${CATKIN_ROOT_PATH}/build_out/pkg_release/"
    mkdir -p "${src_out_dir}"
    mv "${src_tar_name}" "${src_out_dir}/"
    echo "Info: 源码包已保存到:${src_out_dir}/${src_tar_name}"
}


### 主执行流程(优化参数处理)
echo "======================================"
echo "项目名:${PRJ_NAME}"
echo "版本号:${PRJ_VERSION}"
echo "运行平台:${RUN_PLATFORM}"
echo "Catkin工作空间:${CATKIN_ROOT_PATH}"
echo "======================================"

# 1. 版本检查(支持传参或默认)
version_check "$1"
# 2. 构建ROS包
ros_catkin_make
# 3. 准备DEB包文件
prepare_files
# 4. 构建DEB包
release_deb
# 5. 压缩源码
release_src

echo "Info: 构建完成!"
exit 0
