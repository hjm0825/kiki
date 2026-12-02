#!/bin/bash
set -euo pipefail  # 开启严格模式,增强错误检测

##############################################################################
# 1. 基础依赖检查与环境初始化
##############################################################################
# 检查核心工具
required_tools=("lsb_release" "xmllint" "du" "tar" "fakeroot" "dpkg-deb" "sed" "awk")
for tool in "${required_tools[@]}"; do
    if ! command -v "${tool}" &> /dev/null; then
        echo "Err: 必需工具 ${tool} 未安装!请先安装后重试。"
        exit 1
    fi
done

# 自动识别ROS版本(ROS1/ROS2)
detect_ros_version() {
    if [ -n "${ROS_DISTRO:-}" ]; then
        # 检查ROS2环境变量(ROS2专属)
        if [ -n "${ROS_VERSION:-}" ] && [ "${ROS_VERSION}" -eq 2 ]; then
            echo "ros2"
        else
            # ROS1(通过distro判断)
            case "${ROS_DISTRO}" in
                kinetic|melodic|noetic) echo "ros1" ;;
                *) echo "unknown" ;;
            esac
        fi
    else
        echo "unknown"
    fi
}

ROS_TYPE=$(detect_ros_version)
if [ "${ROS_TYPE}" = "unknown" ]; then
    echo "Err: 无法识别ROS版本!请先source ROS环境(setup.bash/setup.zsh)。"
    exit 1
fi
echo "Info: 识别到ROS类型:${ROS_TYPE},发行版:${ROS_DISTRO:-unknown}"

##############################################################################
# 2. 系统信息与平台参数获取(跨平台兼容)
##############################################################################
# 获取系统版本(兼容Debian/Ubuntu)
SYSTEM_VERSION=$(lsb_release -cs)

# 获取系统架构(跨平台兼容:dpkg→Debian系,uname→通用)
if command -v dpkg &> /dev/null; then
    SYSTEM_ARCH=$(dpkg --print-architecture)
else
    # 非Debian系(如RHEL/CentOS),用uname获取架构并转换为deb规范名称
    uname_arch=$(uname -m)
    case "${uname_arch}" in
        x86_64) SYSTEM_ARCH="amd64" ;;
        aarch64) SYSTEM_ARCH="arm64" ;;
        armv7l) SYSTEM_ARCH="armhf" ;;
        i386) SYSTEM_ARCH="i386" ;;
        *) SYSTEM_ARCH="${uname_arch}" ;;
    esac
fi

# 组合运行平台标识
RUN_PLATFORM="${SYSTEM_VERSION}_${SYSTEM_ARCH}"

##############################################################################
# 3. 项目信息提取(兼容ROS1/ROS2的package.xml)
##############################################################################
# 获取脚本所在目录（包目录）
PRJ_ROOT_PATH=$(cd "$(dirname "${BASH_SOURCE[0]}")"; pwd)
echo "Info: 项目包目录:${PRJ_ROOT_PATH}"

# 提取项目名(兼容ROS1/ROS2的package.xml结构)
PRJ_NAME=$(xmllint --xpath "/package/name/text()" "${PRJ_ROOT_PATH}/package.xml" 2>/dev/null | sed 's/^ *\| *$//g')
if [ -z "${PRJ_NAME}" ]; then
    echo "Err: 无法从package.xml提取项目名!"
    exit 1
fi

# DEB包名规范化(替换下划线,添加ROS前缀)
PRJ_NAME_DEB=${PRJ_NAME//'_'/'-'}
if [ "${ROS_TYPE}" = "ros1" ]; then
    DEB_FULL_NAME="ros-${ROS_DISTRO}-leador-${PRJ_NAME_DEB}"
else
    DEB_FULL_NAME="ros-${ROS_DISTRO}-leador-${PRJ_NAME_DEB}"  # ROS2包名规范一致
fi

# 提取版本号（增强容错）
PRJ_VERSION=$(xmllint --xpath "/package/version/text()" "${PRJ_ROOT_PATH}/package.xml" 2>/dev/null | sed 's/^ *\| *$//g')
if [ -z "${PRJ_VERSION}" ]; then
    echo "Err: 无法从package.xml提取版本号!"
    exit 1
fi

# 提取描述信息（支持多行、带缩进的标签）
# 先提取标签内容，再去除缩进和空行
PRJ_DESC=$(xmllint --xpath "string(/package/description)" "${PRJ_ROOT_PATH}/package.xml" 2>/dev/null | \
    sed -e 's/^[[:space:]]*//' -e '/^$/d' -e ':a;N;$!ba;s/\n[[:space:]]*/ /g')
# 设置默认描述（避免空值）
PRJ_DESC=${PRJ_DESC:-"ROS ${ROS_TYPE} message package for CAN communication (${PRJ_NAME})"}
echo "Debug: 提取的项目描述: '${PRJ_DESC}'"

##############################################################################
# 4. 工作空间根目录识别(修复核心逻辑：兼容ROS1 Catkin/ROS2 Colcon)
##############################################################################
find_workspace_root() {
    local current_dir="${PRJ_ROOT_PATH}"
    while true; do
        # 关键修复：检查当前目录的父目录是否包含 src 文件夹
        # Catkin/Colcon工作空间结构：WORKSPACE_ROOT/src/包目录
        local parent_dir=$(dirname "${current_dir}")
        if [ -d "${parent_dir}/src" ]; then
            echo "${parent_dir}"
            return 0
        fi
        # 遍历到根目录终止
        if [ "${current_dir}" = "/" ] || [ "${parent_dir}" = "${current_dir}" ]; then
            return 1
        fi
        current_dir="${parent_dir}"
    done
}

WORKSPACE_ROOT=$(find_workspace_root)
if [ -z "${WORKSPACE_ROOT}" ] || [ ! -d "${WORKSPACE_ROOT}/src" ]; then
    echo "Err: 未找到有效的ROS工作空间根目录!"
    echo "要求：工作空间根目录下必须包含 src 文件夹，包目录需放在 src 目录下（如：WORKSPACE_ROOT/src/your_package）"
    echo "当前包目录: ${PRJ_ROOT_PATH}"
    echo "请检查目录结构是否符合ROS工作空间规范！"
    exit 1
fi
echo "Info: 工作空间根目录:${WORKSPACE_ROOT}"
echo "Info: 工作空间src目录:${WORKSPACE_ROOT}/src"

##############################################################################
# 5. Python版本自动适配(核心优化)
##############################################################################
get_python_executable() {
    if [ "${ROS_TYPE}" = "ros1" ]; then
        case "${ROS_DISTRO}" in
            kinetic|melodic) echo "/usr/bin/python2.7" ;;  # ROS1早期版本用Python2
            noetic) echo "$(command -v python3)" ;;        # ROS1 Noetic强制Python3
            *) echo "$(command -v python3)" ;;
        esac
    else
        # ROS2全系列用Python3
        echo "$(command -v python3)"
    fi
}

PYTHON_EXEC=$(get_python_executable)
if [ -z "${PYTHON_EXEC}" ] || [ ! -f "${PYTHON_EXEC}" ]; then
    echo "Err: 未找到适配的Python解释器!"
    exit 1
fi
echo "Info: 适配Python版本:${PYTHON_EXEC}"

##############################################################################
# 6. 版本检查函数(修复未传参时的未定义变量问题)
##############################################################################
version_check() {
    # 接收参数(允许空字符串)
    local input_version="${1:-}"
    if [ -z "${input_version}" ]; then
        echo "Info: 未传入版本参数,使用package.xml版本:${PRJ_VERSION}"
        return 0
    fi
    if [ "${input_version}" != "${PRJ_VERSION}" ]; then
        echo "Err: 版本不匹配!传入版本:${input_version},package.xml版本:${PRJ_VERSION}"
        exit 1
    fi
    echo "Info: 版本检查通过:${input_version}"
}

##############################################################################
# 7. 构建函数(兼容ROS1 Catkin/ROS2 Colcon)
##############################################################################
# ROS1 Catkin构建(install模式) - 修复目录切换逻辑
ros1_catkin_build() {
    local install_dir="${WORKSPACE_ROOT}/install"
    echo "Info: 开始ROS1 Catkin构建(安装目录:${install_dir})"

    # 临时禁用set -u，因为ROS的setup脚本可能使用未定义变量
    set +u
    # 加载ROS1环境
    local ros_setup="/opt/ros/${ROS_DISTRO}/setup.bash"
    if [ ! -f "${ros_setup}" ]; then
        echo "Err: ROS1环境未找到:${ros_setup}"
        exit 1
    fi
    source "${ros_setup}"
    # 重新启用set -u
    set -u

    # 切换到真正的工作空间根目录（核心修复）
    cd "${WORKSPACE_ROOT}" || {
        echo "Err: 无法切换到工作空间根目录:${WORKSPACE_ROOT}"
        exit 1
    }
    echo "Info: 当前工作目录(构建目录):$(pwd)"

    # 清理构建产物
    echo "Info: 清理${PRJ_NAME}构建产物..."
    catkin_make clean -DCATKIN_WHITELIST_PACKAGES="${PRJ_NAME}" 2>/dev/null || true

    # 构建并安装(指定Python版本)
    echo "Info: 构建并安装${PRJ_NAME}(自动适配CPU核心数)..."
    catkin_make install -DCATKIN_WHITELIST_PACKAGES="${PRJ_NAME}" \
                        -DPYTHON_EXECUTABLE="${PYTHON_EXEC}" \
                        -DCMAKE_INSTALL_PREFIX="${install_dir}" \
                        -j$(nproc) -l$(nproc)  # 自动适配CPU核心数

    # 验证安装目录
    if [ ! -d "${install_dir}" ]; then
        echo "Err: ROS1安装目录未生成!"
        exit 1
    fi
    echo "Info: ROS1构建完成,产物目录:${install_dir}"
}

# ROS2 Colcon构建(install模式)
ros2_colcon_build() {
    local install_dir="${WORKSPACE_ROOT}/install"
    echo "Info: 开始ROS2 Colcon构建(安装目录:${install_dir})"

    # 临时禁用set -u，因为ROS2的setup脚本可能使用未定义变量
    set +u
    # 加载ROS2环境
    local ros_setup="/opt/ros/${ROS_DISTRO}/setup.bash"
    if [ ! -f "${ros_setup}" ]; then
        echo "Err: ROS2环境未找到:${ros_setup}"
        exit 1
    fi
    echo "Info: 加载ROS2环境: ${ros_setup}"
    source "${ros_setup}"
    # 重新启用set -u
    set -u

    # 检查是否成功加载
    if [ -z "${ROS_DISTRO:-}" ]; then
        echo "Err: ROS2环境加载失败"
        exit 1
    fi

    # 切换到工作空间根目录
    cd "${WORKSPACE_ROOT}" || {
        echo "Err: 无法切换到工作空间根目录:${WORKSPACE_ROOT}"
        exit 1
    }
    echo "Info: 当前工作目录:$(pwd)"

    # 清理构建产物
    echo "Info: 清理${PRJ_NAME}构建产物..."
    # colcon clean可能不存在，所以用rm代替
    rm -rf "build/${PRJ_NAME}" "install/${PRJ_NAME}" "log/${PRJ_NAME}" 2>/dev/null || true

    # 构建并安装(ROS2默认Python3,指定安装目录)
    echo "Info: 构建并安装${PRJ_NAME}(自动适配CPU核心数)..."
    colcon build --packages-select "${PRJ_NAME}" \
                 --install-base "${install_dir}" \
                 --cmake-args "-DPYTHON_EXECUTABLE=${PYTHON_EXEC}" \
                 --parallel-workers $(nproc)  # 自动适配CPU核心数

    # 验证安装目录
    if [ ! -d "${install_dir}/${PRJ_NAME}" ]; then
        echo "Err: ROS2安装目录未生成!"
        ls -la "${install_dir}" || true
        exit 1
    fi
    echo "Info: ROS2构建完成,产物目录:${install_dir}/${PRJ_NAME}"
}

# 统一构建入口
run_build() {
    if [ "${ROS_TYPE}" = "ros1" ]; then
        ros1_catkin_build
    else
        ros2_colcon_build
    fi
}

##############################################################################
# 8. DEB包文件准备(兼容ROS1/ROS2目录结构)
##############################################################################
# 增强的安全sed替换函数（支持换行符、引号等特殊字符）
safe_sed_replace() {
    local search="$1"
    local replace="$2"
    local file="$3"

    # 检查参数是否为空
    if [ -z "$search" ] || [ -z "$replace" ] || [ -z "$file" ]; then
        echo "Err: safe_sed_replace 参数为空 - search:'$search' replace:'$replace' file:'$file'"
        return 1
    fi

    # 检查文件是否存在
    if [ ! -f "$file" ]; then
        echo "Err: 文件不存在: $file"
        return 1
    fi

    # 处理替换字符串中的特殊字符：
    # 1. 转义sed元字符
    # 2. 处理换行符（替换为\n）
    # 3. 处理引号（转义单引号，双引号保持原样）
    search_escaped=$(printf '%s\n' "$search" | sed 's/[][\.*^$()+?{|]/\\&/g')
    replace_escaped=$(printf '%s\n' "$replace" | \
        sed -e 's/[][\.*^$()+?{|]/\\&/g' \
            -e "s/'/\\\'/g" \
            -e ':a;N;$!ba;s/\n/\\n/g')

    # 使用单引号包裹替换字符串，避免变量扩展问题
    if sed -i "s|${search_escaped}|${replace_escaped}|g" "$file" 2>&1; then
        echo "Debug: 成功替换 '$search' -> '$replace' 在文件 $file"
        return 0
    else
        echo "Err: sed替换失败 - 文件: $file"
        echo "Debug: 搜索字符串(转义后): '${search_escaped}'"
        echo "Debug: 替换字符串(转义后): '${replace_escaped}'"
        return 1
    fi
}

# 调试函数：检查文件内容
debug_check_file() {
    local file="$1"
    if [ -f "$file" ]; then
        echo "Debug: 检查文件 $file（前5行）:"
        head -n 5 "$file" | cat -A
    else
        echo "Debug: 文件不存在: $file"
    fi
}

prepare_deb_files() {
    local deb_tmp_dir="${PRJ_ROOT_PATH}/deb_tmp"
    local install_dir="${WORKSPACE_ROOT}/install"

    # 清理旧临时目录
    echo "Info: 清理临时目录..."
    rm -rf "${deb_tmp_dir}"
    mkdir -p "${deb_tmp_dir}/DEBIAN"

    # 定义ROS系统安装路径(ROS1/ROS2一致)
    local ros_sys_path="/opt/ros/${ROS_DISTRO}"
    echo "Info: ROS系统路径: ${ros_sys_path}"
    echo "Info: 安装目录: ${install_dir}"

    # 复制产物(根据ROS类型适配路径)
    if [ "${ROS_TYPE}" = "ros1" ]; then
        echo "Info: 处理ROS1产物..."
        # ROS1产物结构:install/[lib/share/include]

        # 1. pkgconfig文件
        if [ -d "${install_dir}/lib/pkgconfig" ]; then
            echo "Info: 复制pkgconfig文件..."
            mkdir -p "${deb_tmp_dir}${ros_sys_path}/lib/pkgconfig"
            # 使用find安全复制文件
            find "${install_dir}/lib/pkgconfig" -maxdepth 1 -type f -name "*${PRJ_NAME}*" | while read -r file; do
                if [ -f "$file" ]; then
                    local filename=$(basename "$file")
                    cp "$file" "${deb_tmp_dir}${ros_sys_path}/lib/pkgconfig/${filename}"
                    echo "Debug: 复制 $file 到 pkgconfig"
                fi
            done

            # 替换pkgconfig文件中的路径
            for file in "${deb_tmp_dir}${ros_sys_path}/lib/pkgconfig/"*; do
                if [ -f "$file" ]; then
                    safe_sed_replace "${install_dir}" "${ros_sys_path}" "$file" || exit 1
                fi
            done
        else
            echo "Warning: pkgconfig目录不存在: ${install_dir}/lib/pkgconfig"
        fi

        # 2. share目录(CMake/msg/package.xml)
        if [ -d "${install_dir}/share/${PRJ_NAME}" ]; then
            echo "Info: 复制share目录..."
            mkdir -p "${deb_tmp_dir}${ros_sys_path}/share"
            cp -r "${install_dir}/share/${PRJ_NAME}" "${deb_tmp_dir}${ros_sys_path}/share/"

            # 处理CMake配置文件
            if [ -d "${deb_tmp_dir}${ros_sys_path}/share/${PRJ_NAME}/cmake" ]; then
                for file in "${deb_tmp_dir}${ros_sys_path}/share/${PRJ_NAME}/cmake/"*; do
                    if [ -f "$file" ]; then
                        safe_sed_replace "${install_dir}" "${ros_sys_path}" "$file" || exit 1
                    fi
                done
            fi
        else
            echo "Warning: share目录不存在: ${install_dir}/share/${PRJ_NAME}"
        fi

        # 3. include目录
        if [ -d "${install_dir}/include/${PRJ_NAME}" ]; then
            echo "Info: 复制include目录..."
            mkdir -p "${deb_tmp_dir}${ros_sys_path}/include"
            cp -r "${install_dir}/include/${PRJ_NAME}" "${deb_tmp_dir}${ros_sys_path}/include/"
        else
            echo "Warning: include目录不存在: ${install_dir}/include/${PRJ_NAME}"
        fi

        # 4. Python产物(根据Python版本适配路径)
        local python_dir
        if [[ "${PYTHON_EXEC}" == *"python2.7"* ]]; then
            python_dir="lib/python2.7/dist-packages"
        else
            python_dir="lib/python3/dist-packages"
        fi
        echo "Info: Python目录: ${python_dir}"

        if [ -d "${install_dir}/${python_dir}/${PRJ_NAME}" ]; then
            echo "Info: 复制Python产物..."
            mkdir -p "${deb_tmp_dir}${ros_sys_path}/${python_dir}"
            cp -r "${install_dir}/${python_dir}/${PRJ_NAME}" "${deb_tmp_dir}${ros_sys_path}/${python_dir}/"
        else
            echo "Err: 未找到Python产物目录!路径:${install_dir}/${python_dir}/${PRJ_NAME}"
            exit 1
        fi

        # 5. 可执行文件
        if [ -d "${install_dir}/lib/${PRJ_NAME}" ]; then
            echo "Info: 复制可执行文件..."
            mkdir -p "${deb_tmp_dir}${ros_sys_path}/lib"
            cp -r "${install_dir}/lib/${PRJ_NAME}" "${deb_tmp_dir}${ros_sys_path}/lib/" 2>/dev/null || true
        fi

    else
        echo "Info: 处理ROS2产物..."
        # ROS2产物结构:install/${PRJ_NAME}/[lib/share/include]
        local ros2_pkg_dir="${install_dir}/${PRJ_NAME}"

        # 检查ROS2包目录是否存在
        if [ ! -d "${ros2_pkg_dir}" ]; then
            echo "Err: ROS2包目录不存在: ${ros2_pkg_dir}"
            echo "请确保构建成功后再运行此脚本"
            exit 1
        fi

        # 1. pkgconfig文件
        if [ -d "${ros2_pkg_dir}/lib/pkgconfig" ]; then
            echo "Info: 复制ROS2 pkgconfig文件..."
            mkdir -p "${deb_tmp_dir}${ros_sys_path}/lib/pkgconfig"
            find "${ros2_pkg_dir}/lib/pkgconfig" -maxdepth 1 -type f | while read -r file; do
                if [ -f "$file" ]; then
                    local filename=$(basename "$file")
                    cp "$file" "${deb_tmp_dir}${ros_sys_path}/lib/pkgconfig/${filename}"
                fi
            done

            for file in "${deb_tmp_dir}${ros_sys_path}/lib/pkgconfig/"*; do
                if [ -f "$file" ]; then
                    safe_sed_replace "${ros2_pkg_dir}" "${ros_sys_path}" "$file" || exit 1
                fi
            done
        fi

        # 2. share目录
        if [ -d "${ros2_pkg_dir}/share/${PRJ_NAME}" ]; then
            echo "Info: 复制ROS2 share目录..."
            mkdir -p "${deb_tmp_dir}${ros_sys_path}/share"
            cp -r "${ros2_pkg_dir}/share/${PRJ_NAME}" "${deb_tmp_dir}${ros_sys_path}/share/"

            if [ -d "${deb_tmp_dir}${ros_sys_path}/share/${PRJ_NAME}/cmake" ]; then
                for file in "${deb_tmp_dir}${ros_sys_path}/share/${PRJ_NAME}/cmake/"*; do
                    if [ -f "$file" ]; then
                        safe_sed_replace "${ros2_pkg_dir}" "${ros_sys_path}" "$file" || exit 1
                    fi
                done
            fi
        else
            echo "Warning: share目录不存在: ${ros2_pkg_dir}/share/${PRJ_NAME}"
        fi

        # 3. include目录
        if [ -d "${ros2_pkg_dir}/include/${PRJ_NAME}" ]; then
            echo "Info: 复制ROS2 include目录..."
            mkdir -p "${deb_tmp_dir}${ros_sys_path}/include"
            cp -r "${ros2_pkg_dir}/include/${PRJ_NAME}" "${deb_tmp_dir}${ros_sys_path}/include/"
        else
            echo "Warning: include目录不存在: ${ros2_pkg_dir}/include/${PRJ_NAME}"
        fi

        # 4. Python产物(ROS2默认Python3)
        local python_dir="lib/python3/dist-packages"
        if [ -d "${ros2_pkg_dir}/${python_dir}/${PRJ_NAME}" ]; then
            echo "Info: 复制ROS2 Python产物..."
            mkdir -p "${deb_tmp_dir}${ros_sys_path}/${python_dir}"
            cp -r "${ros2_pkg_dir}/${python_dir}/${PRJ_NAME}" "${deb_tmp_dir}${ros_sys_path}/${python_dir}/"
        else
            echo "Warning: 未找到ROS2 Python产物目录: ${ros2_pkg_dir}/${python_dir}/${PRJ_NAME}"
            # 对于纯C++包可能没有Python产物，所以不退出
        fi

        # 5. 可执行文件
        if [ -d "${ros2_pkg_dir}/lib/${PRJ_NAME}" ]; then
            echo "Info: 复制ROS2可执行文件..."
            mkdir -p "${deb_tmp_dir}${ros_sys_path}/lib"
            cp -r "${ros2_pkg_dir}/lib/${PRJ_NAME}" "${deb_tmp_dir}${ros_sys_path}/lib/" 2>/dev/null || true
        fi
    fi

    # 生成DEBIAN/control文件
    if [ ! -d "${PRJ_ROOT_PATH}/debian" ]; then
        echo "Err: 缺少debian目录(需包含control模板)!"
        exit 1
    fi
    echo "Info: 复制DEBIAN文件..."
    cp -r "${PRJ_ROOT_PATH}/debian/"* "${deb_tmp_dir}/DEBIAN/" || { echo "Err: 复制debian文件失败!"; exit 1; }

    # 计算包大小(单位:字节)，排除DEBIAN目录（避免控制文件计入）
    if [ -d "${deb_tmp_dir}" ]; then
        local deb_size=$(du -s -b --exclude=DEBIAN "${deb_tmp_dir}" 2>/dev/null | awk '{print $1}')
        deb_size=${deb_size:-0}
        echo "Info: DEB包大小: ${deb_size} 字节"
    else
        echo "Warning: 无法计算DEB包大小"
        deb_size=0
    fi

    # 替换control文件占位符 - 失败立即终止
    echo "Info: 处理DEBIAN/control文件..."
    local control_file="${deb_tmp_dir}/DEBIAN/control"
    if [ -f "${control_file}" ]; then
        debug_check_file "${control_file}"  # 调试：检查原始文件

        safe_sed_replace "__ARCHITECTURE__" "${SYSTEM_ARCH}" "${control_file}" || exit 1
        safe_sed_replace "__PRJ_NAME__" "${DEB_FULL_NAME}" "${control_file}" || exit 1
        safe_sed_replace "__PRJ_VERSION__" "${PRJ_VERSION}" "${control_file}" || exit 1
        safe_sed_replace "__DEB_SIZE__" "${deb_size}" "${control_file}" || exit 1
        safe_sed_replace "__PRJ_DESC__" "${PRJ_DESC}" "${control_file}" || exit 1

        # 调试：检查替换后的文件
        echo "Debug: 替换后的control文件（前10行）:"
        head -n 10 "${control_file}" | cat -A
    else
        echo "Err: control文件不存在: ${control_file}"
        exit 1
    fi

    # 执行额外复制脚本
    if [ -f "${PRJ_ROOT_PATH}/copy_extra.sh" ]; then
        echo "Info: 执行额外复制脚本 copy_extra.sh..."
        source "${PRJ_ROOT_PATH}/copy_extra.sh" "${deb_tmp_dir}" "${ros_sys_path}" || { echo "Err: 额外复制脚本执行失败!"; exit 1; }
    fi

    echo "Info: DEB包文件准备完成"
}

##############################################################################
# 9. DEB包构建与验证(兼容ROS1/ROS2产物) - 修复权限设置逻辑
##############################################################################
build_deb() {
    local deb_name="${DEB_FULL_NAME}-${PRJ_VERSION}_${RUN_PLATFORM}.deb"
    local deb_tmp_dir="${PRJ_ROOT_PATH}/deb_tmp"
    local deb_out_dir="${WORKSPACE_ROOT}/build_out/debs/"

    # 确保DEBIAN目录权限正确（目录需可执行才能进入）
    echo "Info: 设置DEBIAN目录权限..."
    chmod 755 "${deb_tmp_dir}/DEBIAN" 2>/dev/null || true
    echo "Debug: DEBIAN目录权限: $(stat -c "%a" "${deb_tmp_dir}/DEBIAN" 2>/dev/null || echo 'unknown')"

    # 拆分权限设置：
    # 1. 维护脚本（postinst/prerm/postrm/preinst）设为 755（可执行）
    # 2. 其他文件（control/copyright等）设为 644（只读）
    local maintainer_scripts=("postinst" "prerm" "postrm" "preinst")
    for script in "${maintainer_scripts[@]}"; do
        local script_path="${deb_tmp_dir}/DEBIAN/${script}"
        if [ -f "${script_path}" ]; then
            chmod 755 "${script_path}"
            echo "Debug: 维护脚本 ${script} 权限设置为 755（实际: $(stat -c "%a" "${script_path}" 2>/dev/null || echo 'unknown')）"
        fi
    done

    # 设置非维护脚本文件权限为 644
    for file in "${deb_tmp_dir}/DEBIAN/"*; do
        if [ -f "${file}" ] && ! [[ " ${maintainer_scripts[@]} " =~ " $(basename "${file}") " ]]; then
            chmod 644 "${file}"
            echo "Debug: 配置文件 $(basename "${file}") 权限设置为 644（实际: $(stat -c "%a" "${file}" 2>/dev/null || echo 'unknown')）"
        fi
    done

    # 构建DEB包
    echo "Info: 构建DEB包:${deb_name}"
    if ! fakeroot dpkg-deb -b "${deb_tmp_dir}" "${deb_name}" 2>&1; then
        echo "Err: dpkg-deb 构建失败!"
        # 打印权限调试信息，便于排查
        echo "Debug: DEBIAN目录下文件权限详情:"
        ls -l "${deb_tmp_dir}/DEBIAN/" 2>/dev/null || true
        exit 1
    fi

    # 验证DEB包是否生成
    if [ ! -f "${deb_name}" ]; then
        echo "Err: DEB包未生成!"
        exit 1
    fi

    # 验证DEB包内容(根据ROS类型检查关键产物)
    echo "Info: 验证DEB包内容..."
    local python_msg_pattern
    if [[ "${PYTHON_EXEC}" == *"python2.7"* ]]; then
        python_msg_pattern="python2.7/dist-packages/${PRJ_NAME}/msg/_"
    else
        python_msg_pattern="python3/dist-packages/${PRJ_NAME}/msg/_"
    fi

    if ! dpkg-deb -c "${deb_name}" | grep -q "${python_msg_pattern}"; then
        echo "Warning: DEB包中未找到Python消息类(可能正常,如纯C++包)!"
        echo "DEB包中Python相关内容:"
        dpkg-deb -c "${deb_name}" | grep -E "dist-packages/${PRJ_NAME}" || true
    else
        echo "Info: DEB包Python消息类验证通过"
    fi

    # 移动DEB包到输出目录
    mkdir -p "${deb_out_dir}"
    mv "${deb_name}" "${deb_out_dir}/" || { echo "Err: 移动DEB包失败!"; exit 1; }
    echo "Info: DEB包已保存到:${deb_out_dir}/${deb_name}"

    # 清理临时目录
    rm -rf "${deb_tmp_dir}"
}

##############################################################################
# 10. 源码压缩(保持原逻辑)
##############################################################################
build_source_tar() {
    local src_tar_name="${PRJ_NAME}_${PRJ_VERSION}_${ROS_TYPE}_${RUN_PLATFORM}.tar.gz"
    local src_out_dir="${WORKSPACE_ROOT}/build_out/pkg_release/"

    echo "Info: 压缩源码包:${src_tar_name}"
    cd "${PRJ_ROOT_PATH}" || exit 1
    tar zcf "${src_tar_name}" --exclude=".git" --exclude="deb_tmp" --exclude="*.deb" --exclude="*.tar.gz" --exclude="*.swp" * 2>/dev/null || {
        echo "Warning: 源码压缩过程中出现警告(可能是临时文件)";
    }

    # 移动源码包
    mkdir -p "${src_out_dir}"
    mv "${src_tar_name}" "${src_out_dir}/" 2>/dev/null || { echo "Err: 移动源码包失败!"; exit 1; }
    echo "Info: 源码包已保存到:${src_out_dir}/${src_tar_name}"
}

##############################################################################
# 主执行流程
##############################################################################
echo "======================================"
echo "项目名:${PRJ_NAME}"
echo "版本号:${PRJ_VERSION}"
echo "ROS类型:${ROS_TYPE}(${ROS_DISTRO})"
echo "平台:${RUN_PLATFORM}"
echo "工作空间:${WORKSPACE_ROOT}"
echo "Python解释器:${PYTHON_EXEC}"
echo "DEB包名:${DEB_FULL_NAME}"
echo "项目描述:${PRJ_DESC}"
echo "======================================"

# 1. 版本检查(修复:传递参数,允许空字符串)
version_check "${1:-}"

# 2. 构建ROS包
run_build

# 3. 准备DEB文件
prepare_deb_files

# 4. 构建DEB包
build_deb

# 5. 压缩源码
build_source_tar

echo "======================================"
echo "Info: 所有构建任务完成!"
echo "DEB包路径:${WORKSPACE_ROOT}/build_out/debs/${DEB_FULL_NAME}-${PRJ_VERSION}_${RUN_PLATFORM}.deb"
echo "源码包路径:${WORKSPACE_ROOT}/build_out/pkg_release/${PRJ_NAME}_${PRJ_VERSION}_${ROS_TYPE}_${RUN_PLATFORM}.tar.gz"
echo "======================================"
exit 0
