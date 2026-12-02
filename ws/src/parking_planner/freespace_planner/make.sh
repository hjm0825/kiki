#!/bin/bash
set -eo pipefail

##############################################################################
# 颜色输出函数
##############################################################################
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo_color() {
    local color=$1
    shift
    echo -e "${color}$*${NC}"
}

echo_info() {
    echo_color "$BLUE" "[INFO] $*"
}

echo_success() {
    echo_color "$GREEN" "[SUCCESS] $*"
}

echo_warning() {
    echo_color "$YELLOW" "[WARNING] $*"
}

echo_error() {
    echo_color "$RED" "[ERROR] $*"
}

##############################################################################
# 全局变量初始化
##############################################################################
# 脚本所在目录（项目根目录）
PRJ_ROOT_PATH=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# 获取脚本所在目录的实际名称（用于复制后重命名）
PRJ_DIR_NAME=$(basename "${PRJ_ROOT_PATH}")
# 临时独立工作空间路径（编译完成后可删除）
TEMP_WS="/tmp/messages_temp_ws"
# 全局变量（后续赋值）
ROS_TYPE=""
ROS_DISTRO=""
RUN_PLATFORM=""
PRJ_NAME=""
PRJ_VERSION=""
PRJ_DESC=""
PRJ_NAME_DEB=""
DEB_FULL_NAME=""
WORKSPACE_ROOT=""

##############################################################################
# 配置文件处理函数
##############################################################################
copy_ros_configs() {
    local ros_type=$1
    echo_info "复制${ros_type}专属配置文件到项目根目录..."

    # 备份原有配置文件(如果存在)
    [ -f "${PRJ_ROOT_PATH}/CMakeLists.txt" ] && mv "${PRJ_ROOT_PATH}/CMakeLists.txt" "${PRJ_ROOT_PATH}/CMakeLists.txt.bak" || true
    [ -f "${PRJ_ROOT_PATH}/package.xml" ] && mv "${PRJ_ROOT_PATH}/package.xml" "${PRJ_ROOT_PATH}/package.xml.bak" || true

    # 复制对应版本配置文件
    if [ "${ros_type}" = "ros1" ]; then
        cp "${PRJ_ROOT_PATH}/cmake/CMakeLists_ros1.txt" "${PRJ_ROOT_PATH}/CMakeLists.txt" || {
            echo_error "复制ROS1 CMake配置失败!"
            exit 1
        }
        cp "${PRJ_ROOT_PATH}/package/package_ros1.xml" "${PRJ_ROOT_PATH}/package.xml" || {
            echo_error "复制ROS1 package.xml失败!"
            exit 1
        }
    else
        cp "${PRJ_ROOT_PATH}/cmake/CMakeLists_ros2.txt" "${PRJ_ROOT_PATH}/CMakeLists.txt" || {
            echo_error "复制ROS2 CMake配置失败!"
            exit 1
        }
        cp "${PRJ_ROOT_PATH}/package/package_ros2.xml" "${PRJ_ROOT_PATH}/package.xml" || {
            echo_error "复制ROS2 package.xml失败!"
            exit 1
        }
    fi

    echo_success "${ros_type}配置文件复制完成"
}

cleanup_configs() {
    echo_info "恢复原有配置文件..."
    [ -f "${PRJ_ROOT_PATH}/CMakeLists.txt.bak" ] && mv "${PRJ_ROOT_PATH}/CMakeLists.txt.bak" "${PRJ_ROOT_PATH}/CMakeLists.txt" || true
    [ -f "${PRJ_ROOT_PATH}/package.xml.bak" ] && mv "${PRJ_ROOT_PATH}/package.xml.bak" "${PRJ_ROOT_PATH}/package.xml" || true

    echo_info "清理临时工作空间..."
    # 增加清理容错：如果目录不存在，跳过且不报错
    if [ -d "${TEMP_WS}" ]; then
        rm -rf "${TEMP_WS}" && echo_success "临时工作空间清理完成" || echo_warning "临时工作空间清理失败"
    else
        echo_info "临时工作空间不存在，无需清理"
    fi

    rm "${PRJ_ROOT_PATH}/CMakeLists.txt" 
    rm "${PRJ_ROOT_PATH}/package.xml"
    echo_success "清理完成"
}

##############################################################################
# 环境检测与初始化函数
##############################################################################
# 检测系统已安装的ROS发行版
detect_installed_ros() {
    local ros1_distros=("noetic" "melodic" "kinetic")
    local ros2_distros=("humble" "foxy" "iron" "jazzy" "rolling")

    # 优先检测ROS1
    for distro in "${ros1_distros[@]}"; do
        if [ -d "/opt/ros/${distro}" ]; then
            echo "ros1:${distro}"
            return 0
        fi
    done

    # 检测ROS2
    for distro in "${ros2_distros[@]}"; do
        if [ -d "/opt/ros/${distro}" ]; then
            echo "ros2:${distro}"
            return 0
        fi
    done

    echo "unknown:unknown"
    return 1
}

check_ros_environment() {
    # 尝试从环境变量获取
    local env_ros_version=${ROS_VERSION:-}
    local env_ros_distro=${ROS_DISTRO:-}

    # 如果环境变量不完整，主动检测系统安装的ROS
    if [ -z "${env_ros_version}" ] || [ -z "${env_ros_distro}" ]; then
        echo_warning "未从环境变量获取完整ROS信息，开始检测系统已安装的ROS..."
        local detected_ros=$(detect_installed_ros)
        ROS_TYPE=$(echo "${detected_ros}" | cut -d':' -f1)
        ROS_DISTRO=$(echo "${detected_ros}" | cut -d':' -f2)

        if [ "${ROS_TYPE}" = "unknown" ]; then
            echo_error "未检测到系统中安装的ROS环境!"
            echo_error "请确认已安装ROS1/ROS2，或手动source对应环境后重试"
            return 1
        fi

        echo_info "自动检测到系统安装: ${ROS_TYPE} ${ROS_DISTRO}"
        # 加载对应ROS环境
        if ! source "/opt/ros/${ROS_DISTRO}/setup.bash" >/dev/null 2>&1; then
            echo_error "加载${ROS_TYPE} ${ROS_DISTRO}环境失败!"
            return 1
        fi
        echo_success "成功加载${ROS_TYPE} ${ROS_DISTRO}环境"
    else
        # 使用环境变量中的值
        if [ "${env_ros_version}" = "2" ] || [ "${env_ros_version}" -eq 2 ]; then
            ROS_TYPE="ros2"
        else
            ROS_TYPE="ros1"
        fi
        ROS_DISTRO=${env_ros_distro}
        echo_info "从环境变量获取: ${ROS_TYPE} ${ROS_DISTRO}"
    fi

    return 0
}

get_system_info() {
    # 系统版本
    if command -v lsb_release >/dev/null 2>&1; then
        SYSTEM_VERSION=$(lsb_release -cs 2>/dev/null || echo "unknown")
    else
        SYSTEM_VERSION="unknown"
    fi

    # 系统架构
    if command -v dpkg >/dev/null 2>&1; then
        SYSTEM_ARCH=$(dpkg --print-architecture 2>/dev/null || echo "unknown")
    else
        case "$(uname -m)" in
            x86_64) SYSTEM_ARCH="amd64" ;;
            aarch64) SYSTEM_ARCH="arm64" ;;
            armv7l) SYSTEM_ARCH="armhf" ;;
            *) SYSTEM_ARCH="unknown" ;;
        esac
    fi

    echo "${SYSTEM_VERSION}_${SYSTEM_ARCH}"
}

find_workspace_root() {
    echo_info "查找ROS工作空间根目录..." >&2
    local current_dir="${PRJ_ROOT_PATH}"
    
    # 第一步:从脚本目录向上遍历,寻找ROS工作空间特征(src目录 + src下有package相关文件)
    while [ "${current_dir}" != "/" ]; do
        # ROS工作空间核心特征:存在src目录,且src下有至少一个ROS包(含package.xml/CMakeLists.txt)
        if [ -d "${current_dir}/src" ]; then
            # 检查src下是否有ROS包特征(优先找systemgroup,兼容原有逻辑；无则找任意package.xml)
            if [ -d "${current_dir}/src/systemgroup" ] || 
                find "${current_dir}/src" -maxdepth 3 -name "package.xml" -type f | grep -q .; then
                echo_info "找到工作空间根目录: ${current_dir}" >&2
                echo "${current_dir}"
                return 0
            fi
        fi
        current_dir=$(dirname "${current_dir}")
    done

    # 第二步:检查是否通过环境变量手动指定了工作空间(兼容特殊场景)
    if [ -n "${ROS_WORKSPACE_ROOT}" ]; then
        if [ -d "${ROS_WORKSPACE_ROOT}/src" ]; then
            echo_info "使用环境变量指定的工作空间根目录: ${ROS_WORKSPACE_ROOT}" >&2
            echo "${ROS_WORKSPACE_ROOT}"
            return 0
        else
            echo_warning "环境变量ROS_WORKSPACE_ROOT指定的路径无效: ${ROS_WORKSPACE_ROOT}" >&2
        fi
    fi

    # 第三步:未找到时明确报错,而非使用写死路径
    echo_error "无法自动识别ROS工作空间根目录！" >&2
    echo_error "原因:从脚本目录(${PRJ_ROOT_PATH})向上遍历未找到符合特征的ROS工作空间(需包含src目录,且src下有ROS包)" >&2
    echo_error "解决方法:" >&2
    echo_error "  1. 确认脚本所在目录属于某个ROS工作空间的src子目录(如:ws/src/xxx/xxx)" >&2
    echo_error "  2. 手动指定工作空间:export ROS_WORKSPACE_ROOT=/你的/工作空间路径 后重新执行脚本" >&2
    exit 1
}

##############################################################################
# 消息文件检查函数
##############################################################################
check_msg_files() {
    echo_info "检查消息文件..."

    local msg_dir="${PRJ_ROOT_PATH}/msg"
    local srv_dir="${PRJ_ROOT_PATH}/srv"
    local has_header_issue=false

    # 检查msg目录
    if [ -d "$msg_dir" ]; then
        for msg_file in "$msg_dir"/*.msg; do
            [ -f "$msg_file" ] || continue
            if grep -q "^\s*Header\s" "$msg_file" && ! grep -q "^\s*std_msgs/Header\s" "$msg_file"; then
                echo_warning "文件 $msg_file 使用了未限定的类型"
                has_header_issue=true
            fi
        done
    else
        echo_warning "消息目录不存在: $msg_dir"
    fi

    # 检查srv目录
    if [ -d "$srv_dir" ]; then
        for srv_file in "$srv_dir"/*.srv; do
            [ -f "$srv_file" ] || continue
            if grep -q "^\s*Header\s" "$srv_file" && ! grep -q "^\s*std_msgs/Header\s" "$srv_file"; then
                echo_warning "文件 $srv_file 使用了未限定的类型"
                has_header_issue=true
            fi
        done
    fi

    if [ "$has_header_issue" = true ]; then
        echo_error "发现消息/服务文件中使用了未限定命名空间的Header类型!"
        echo "在ROS2中,Header类型必须使用完整命名空间: std_msgs/Header"
        echo "请修改消息文件后重试。"
        return 1
    fi

    echo_success "消息文件检查通过"
    return 0
}

##############################################################################
# 包信息处理函数
##############################################################################
check_split_configs() {
    echo_info "检查${ROS_TYPE}专属配置文件..."
    if [ "${ROS_TYPE}" = "ros1" ]; then
        if [ ! -f "${PRJ_ROOT_PATH}/cmake/CMakeLists_ros1.txt" ]; then
            echo_error "ROS1 CMake配置文件缺失: ${PRJ_ROOT_PATH}/cmake/CMakeLists_ros1.txt"
            exit 1
        fi
        if [ ! -f "${PRJ_ROOT_PATH}/package/package_ros1.xml" ]; then
            echo_error "ROS1 package.xml缺失: ${PRJ_ROOT_PATH}/package/package_ros1.xml"
            exit 1
        fi
    else
        if [ ! -f "${PRJ_ROOT_PATH}/cmake/CMakeLists_ros2.txt" ]; then
            echo_error "ROS2 CMake配置文件缺失: ${PRJ_ROOT_PATH}/cmake/CMakeLists_ros2.txt"
            exit 1
        fi
        if [ ! -f "${PRJ_ROOT_PATH}/package/package_ros2.xml" ]; then
            echo_error "ROS2 package.xml缺失: ${PRJ_ROOT_PATH}/package/package_ros2.xml"
            exit 1
        fi
    fi
    echo_success "${ROS_TYPE}专属配置文件检查通过"
}

extract_package_info() {
    echo_info "提取${ROS_TYPE}包信息..."
    # 先复制临时配置文件用于提取信息
    local temp_package_xml="${PRJ_ROOT_PATH}/package_${ROS_TYPE}.xml.tmp"
    if [ "${ROS_TYPE}" = "ros1" ]; then
        cp "${PRJ_ROOT_PATH}/package/package_ros1.xml" "${temp_package_xml}"
    else
        cp "${PRJ_ROOT_PATH}/package/package_ros2.xml" "${temp_package_xml}"
    fi

    # 提取包名（去除前后空格）
    PRJ_NAME=$(grep '<name>' "${temp_package_xml}" | head -1 | sed -e 's/<name>//g' -e 's/<\/name>//g' -e 's/^[ \t]*//' -e 's/[ \t]*$//')
    # 提取版本号（去除前后空格）
    PRJ_VERSION=$(grep '<version>' "${temp_package_xml}" | head -1 | sed -e 's/<version>//g' -e 's/<\/version>//g' -e 's/^[ \t]*//' -e 's/[ \t]*$//')
    # 提取描述
    PRJ_DESC=$(grep -A 10 '<description>' "${temp_package_xml}" | grep -v '</description>' | grep -v '<description>' | sed -e 's/^[ \t]*//' -e 's/[ \t]*$//' | tr -d '\n' | head -1 || echo "No description")

    echo_info "提取包信息：名称=${PRJ_NAME}, 版本=${PRJ_VERSION}, 描述=${PRJ_DESC}"
    # 打印目录名和包名的对比，便于调试
    echo_info "物理目录名: ${PRJ_DIR_NAME}, 包名: ${PRJ_NAME}"

    # 删除临时文件
    rm -f "${temp_package_xml}"

    if [ -z "${PRJ_NAME}" ]; then
        echo_error "无法从${ROS_TYPE} package.xml提取包名! 请检查package_ros1.xml的<name>标签"
        exit 1
    fi

    if [ -z "${PRJ_VERSION}" ]; then
        echo_error "无法从${ROS_TYPE} package.xml提取版本号! 请检查package_ros1.xml的<version>标签"
        exit 1
    fi

    # DEB包名规范化
    PRJ_NAME_DEB=${PRJ_NAME//_/-}
    DEB_FULL_NAME="ros-${ROS_DISTRO}-leador-${PRJ_NAME_DEB}"
}

version_check() {
    local input_version="${1:-}"
    if [ -n "${input_version}" ] && [ "${input_version}" != "${PRJ_VERSION}" ]; then
        echo_error "版本不匹配!"
        echo "     输入版本: ${input_version}"
        echo "     package.xml版本: ${PRJ_VERSION}"
        exit 1
    fi
    echo_info "版本检查通过: ${PRJ_VERSION}"
}

##############################################################################
# ROS编译函数
##############################################################################
init_temp_ws() {
    echo_info "创建临时独立ROS工作空间: ${TEMP_WS}"

    # 强制清理旧的临时目录（避免残留）
    if [ -d "${TEMP_WS}" ]; then
        rm -rf "${TEMP_WS}" || {
            echo_error "清理旧临时工作空间失败: ${TEMP_WS}"
            exit 1
        }
    fi

    # 创建临时工作空间目录（分层创建，确保路径存在）
    mkdir -p "${TEMP_WS}/src" || {
        echo_error "创建临时工作空间失败: ${TEMP_WS}/src"
        exit 1
    }

    # 复制整个包目录到临时工作空间
    echo_info "复制项目目录到临时工作空间: ${PRJ_ROOT_PATH} -> ${TEMP_WS}/src/${PRJ_DIR_NAME}"
    cp -r "${PRJ_ROOT_PATH}" "${TEMP_WS}/src/" || {
        echo_error "复制项目目录失败! 源路径: ${PRJ_ROOT_PATH}, 目标路径: ${TEMP_WS}/src/"
        exit 1
    }

    # 如果目录名和包名不一致，重命名目录
    local copied_dir="${TEMP_WS}/src/${PRJ_DIR_NAME}"
    local target_dir="${TEMP_WS}/src/${PRJ_NAME}"
    if [ "${PRJ_DIR_NAME}" != "${PRJ_NAME}" ]; then
        echo_info "目录名与包名不一致，执行重命名: ${copied_dir} -> ${target_dir}"
        mv "${copied_dir}" "${target_dir}" || {
            echo_error "重命名目录失败! 源路径: ${copied_dir}, 目标路径: ${target_dir}"
            exit 1
        }
    fi

    # 验证目标目录是否存在
    if [ ! -d "${target_dir}" ]; then
        echo_error "临时工作空间中项目目录不存在: ${target_dir}"
        echo_error "复制后的目录列表："
        ls -la "${TEMP_WS}/src/" || true
        exit 1
    fi

    echo_success "临时工作空间初始化完成"
}

ros1_catkin_build() {
    echo "======================================"
    echo "开始ROS1 (${ROS_DISTRO}) 构建 (隔离模式)"
    echo "======================================"

    # 初始化临时工作空间
    init_temp_ws

    local install_dir="${TEMP_WS}/install"
    local ros_setup="/opt/ros/${ROS_DISTRO}/setup.bash"

    # 验证ROS安装目录
    if [ ! -f "${ros_setup}" ]; then
        echo_error "ROS1安装目录不存在: ${ros_setup}"
        echo_error "已检测到的ROS1发行版: noetic/melodic/kinetic"
        exit 1
    fi

    # 安全加载ROS环境并编译
    (
        set +u
        source "${ros_setup}"

        # 加载主工作空间，确保能找到 ld_planning_msgs 等依赖包
        if [ -f "${WORKSPACE_ROOT}/devel/setup.bash" ]; then
            source "${WORKSPACE_ROOT}/devel/setup.bash"
        elif [ -f "${WORKSPACE_ROOT}/install_isolated/setup.bash" ]; then
            source "${WORKSPACE_ROOT}/install_isolated/setup.bash"
        fi

        echo_info "编译环境 CMAKE_PREFIX_PATH=${CMAKE_PREFIX_PATH}"
        set -e

        cd "${TEMP_WS}" || {
            echo_error "无法进入临时工作空间: ${TEMP_WS}"
            exit 1
        }

        echo_info "开始catkin_make编译..."
        catkin_make \
            --cmake-args \
                -DCMAKE_BUILD_TYPE=Release \
                -DPYTHON_EXECUTABLE=$([ "${ROS_DISTRO}" = "noetic" ] && echo /usr/bin/python3 || echo /usr/bin/python2) \
                -DCATKIN_ENABLE_TESTING=OFF

        # 创建install目录（避免权限问题）
        mkdir -p "${install_dir}" || {
            echo_error "创建install目录失败: ${install_dir}"
            exit 1
        }

        catkin_make install --cmake-args -DCMAKE_INSTALL_PREFIX="${install_dir}"

        # 验证编译结果
        local share_dir="${install_dir}/share/${PRJ_NAME}"
        local include_dir="${install_dir}/include/${PRJ_NAME}"
        if [ -d "${share_dir}" ]; then
            echo_success "${PRJ_NAME}编译成功，消息文件路径: ${share_dir}"
            ls -la "${share_dir}/msg/" 2>/dev/null || true
        else
            echo_error "${PRJ_NAME}编译失败，未找到share目录"
            exit 1
        fi

        if [ -d "${include_dir}" ]; then
            echo_success "${PRJ_NAME} C++头文件生成成功: ${include_dir}"
        fi

        # 复制产物到主工作空间install目录
        mkdir -p "${WORKSPACE_ROOT}/install_isolated"
        cp -r "${install_dir}/"* "${WORKSPACE_ROOT}/install_isolated/" 2>/dev/null || true
    )

    echo_success "ROS1构建完成"
}

ros2_colcon_build() {
    echo "======================================"
    echo "开始ROS2 (${ROS_DISTRO}) 构建"
    echo "======================================"

    local install_dir="${WORKSPACE_ROOT}/install"
    local ros_setup="/opt/ros/${ROS_DISTRO}/setup.bash"

    # 验证ROS安装目录
    if [ ! -f "${ros_setup}" ]; then
        echo_error "ROS2安装目录不存在: ${ros_setup}"
        echo_error "已检测到的ROS2发行版: humble/foxy/iron"
        exit 1
    fi

    # 安全加载ROS环境并编译
    (
        set +u
        source "${ros_setup}"

        # 加载主工作空间，确保能找到 ld_planning_msgs 等依赖包
        if [ -f "${WORKSPACE_ROOT}/devel/setup.bash" ]; then
            source "${WORKSPACE_ROOT}/devel/setup.bash"
        elif [ -f "${WORKSPACE_ROOT}/install_isolated/setup.bash" ]; then
            source "${WORKSPACE_ROOT}/install_isolated/setup.bash"
        fi

        echo_info "编译环境 CMAKE_PREFIX_PATH=${CMAKE_PREFIX_PATH}"
        set -e

        cd "${WORKSPACE_ROOT}" || exit 1

        echo_info "清理构建产物..."
        rm -rf "${WORKSPACE_ROOT}/build/${PRJ_NAME}" 2>/dev/null || true
        rm -rf "${WORKSPACE_ROOT}/install/${PRJ_NAME}" 2>/dev/null || true
        rm -rf "${WORKSPACE_ROOT}/log/${PRJ_NAME}" 2>/dev/null || true

        echo_info "开始colcon build编译..."
        colcon build \
            --packages-up-to "${PRJ_NAME}" \
            --install-base "${install_dir}" \
            --cmake-args \
                -DCMAKE_BUILD_TYPE=Release \
                -DBUILD_TESTING=OFF \
                -DCMAKE_EXPORT_COMPILE_COMMANDS=ON \
            --parallel-workers $(nproc) \
            --event-handlers console_direct+

        local build_result=$?

        if [ $build_result -ne 0 ]; then
            echo_error "构建失败,错误代码: $build_result"
            local log_file=$(find "${WORKSPACE_ROOT}/log" -name "*.log" -type f | grep -E "${PRJ_NAME}|build" | head -1)
            if [ -f "$log_file" ]; then
                echo_error "构建日志详情 (最后50行):"
                tail -50 "$log_file"
            fi
            exit $build_result
        fi

        if [ ! -d "${install_dir}/${PRJ_NAME}" ]; then
            echo_error "构建失败,安装目录不存在: ${install_dir}/${PRJ_NAME}"
            exit 1
        fi

        echo_info "检查生成的消息文件..."
        # 检查C++头文件
        if [ -d "${install_dir}/${PRJ_NAME}/include/${PRJ_NAME}/msg" ]; then
            echo_info "找到C++头文件: ${install_dir}/${PRJ_NAME}/include/${PRJ_NAME}/msg"
            ls -la "${install_dir}/${PRJ_NAME}/include/${PRJ_NAME}/msg/" | head -10
        else
            echo_warning "未找到C++消息头文件"
        fi

        # 查找Python消息文件
        local python_msg_dir=$(find "${install_dir}/${PRJ_NAME}" -path "*/python*/site-packages/${PRJ_NAME}/msg" -type d 2>/dev/null | head -1)
        if [ -d "${python_msg_dir}" ]; then
            echo_info "找到Python消息文件: ${python_msg_dir}"
        else
            echo_warning "未找到Python消息文件"
        fi
    )

    echo_success "ROS2构建完成"
}

run_build() {
    # 检查消息文件
    if ! check_msg_files; then
        echo_error "消息文件检查失败,请修复后重试"
        exit 1
    fi

    if [ "${ROS_TYPE}" = "ros1" ]; then
        ros1_catkin_build
    else
        ros2_colcon_build
    fi
}

##############################################################################
# DEB包构建相关函数
##############################################################################
safe_sed_replace() {
    local search="$1"
    local replace="$2"
    local file="$3"

    if [ ! -f "$file" ]; then
        echo_warning "文件不存在: $file"
        return 1
    fi

    # 转义特殊字符
    search_escaped=$(printf '%s\n' "$search" | sed -e 's/[\/&]/\\&/g')
    replace_escaped=$(printf '%s\n' "$replace" | sed -e 's/[\/&]/\\&/g')

    sed -i.bak "s/${search_escaped}/${replace_escaped}/g" "$file" && rm -f "$file.bak"
    return $?
}

generate_ros2_env_scripts() {
    local deb_tmp_dir=$1
    local ros_sys_path="/opt/ros/${ROS_DISTRO}"

    # 生成postinst脚本
    cat > "${deb_tmp_dir}/DEBIAN/postinst" << EOF
#!/bin/bash
set -e

ldconfig || true

echo "======================================"
echo "Successfully installed ${DEB_FULL_NAME}"
echo "Please run: source /opt/ros/${ROS_DISTRO}/setup.bash"
echo "======================================"

exit 0
EOF

    # 生成postrm脚本
    cat > "${deb_tmp_dir}/DEBIAN/postrm" << EOF
#!/bin/bash
set -e

ldconfig || true

exit 0
EOF

    # 设置脚本权限
    chmod 755 "${deb_tmp_dir}/DEBIAN/postinst"
    chmod 755 "${deb_tmp_dir}/DEBIAN/postrm"

    echo_info "生成ROS2环境配置脚本完成"
}

prepare_deb_files() {
    echo "======================================"
    echo "准备DEB包文件"
    echo "======================================"

    local deb_tmp_dir="${PRJ_ROOT_PATH}/deb_tmp"
    # ROS1使用临时工作空间的安装目录，ROS2使用主工作空间目录
    if [ "${ROS_TYPE}" = "ros1" ]; then
        local install_dir="${TEMP_WS}/install"
    else
        local install_dir="${WORKSPACE_ROOT}/install"
    fi
    local ros_sys_path="/opt/ros/${ROS_DISTRO}"
    local SYSTEM_ARCH=$(echo "${RUN_PLATFORM}" | awk -F '_' '{print $2}')

    # 清理临时目录
    echo_info "清理临时目录..."
    rm -rf "${deb_tmp_dir}"
    mkdir -p "${deb_tmp_dir}/DEBIAN"

    if [ "${ROS_TYPE}" = "ros1" ]; then
        # ROS1文件复制逻辑
        echo_info "处理ROS1文件..."
        # share目录
        if [ -d "${install_dir}/share/${PRJ_NAME}" ]; then
            mkdir -p "${deb_tmp_dir}${ros_sys_path}/share"
            cp -r "${install_dir}/share/${PRJ_NAME}" "${deb_tmp_dir}${ros_sys_path}/share/"
            echo_info "复制share目录完成"
        else
            echo_warning "未找到ROS1 share目录: ${install_dir}/share/${PRJ_NAME}"
        fi

        # include目录
        if [ -d "${install_dir}/include/${PRJ_NAME}" ]; then
            mkdir -p "${deb_tmp_dir}${ros_sys_path}/include"
            cp -r "${install_dir}/include/${PRJ_NAME}" "${deb_tmp_dir}${ros_sys_path}/include/"
            echo_info "复制include目录完成"
        fi

        # lib目录 (pkgconfig)
        if [ -d "${install_dir}/lib/pkgconfig" ]; then
            mkdir -p "${deb_tmp_dir}${ros_sys_path}/lib/pkgconfig"
            find "${install_dir}/lib/pkgconfig" -name "*${PRJ_NAME}*" -exec cp {} "${deb_tmp_dir}${ros_sys_path}/lib/pkgconfig/" \; 2>/dev/null || true
            echo_info "复制pkgconfig文件完成"
        fi

        # 动态库(.so) —— catkin安装到 install/lib/ 下(install(TARGETS) LIBRARY/ARCHIVE DESTINATION)
        if ls "${install_dir}/lib/"*.so* >/dev/null 2>&1; then
            mkdir -p "${deb_tmp_dir}${ros_sys_path}/lib"
            cp -a "${install_dir}/lib/"*.so* "${deb_tmp_dir}${ros_sys_path}/lib/"
            echo_info "复制动态库(.so)完成"
        else
            echo_warning "未找到动态库(.so): ${install_dir}/lib/"
        fi

        # 可执行节点 —— catkin安装到 install/lib/${PRJ_NAME}/ 下(install(TARGETS) RUNTIME DESTINATION)
        if [ -d "${install_dir}/lib/${PRJ_NAME}" ]; then
            mkdir -p "${deb_tmp_dir}${ros_sys_path}/lib/${PRJ_NAME}"
            cp -r "${install_dir}/lib/${PRJ_NAME}/"* "${deb_tmp_dir}${ros_sys_path}/lib/${PRJ_NAME}/"
            echo_info "复制可执行节点完成"
        else
            echo_warning "未找到可执行节点目录: ${install_dir}/lib/${PRJ_NAME}"
        fi

        # Python文件
        local python_versions=("python3" "python2.7")
        for pyver in "${python_versions[@]}"; do
            local python_path="${install_dir}/lib/${pyver}/dist-packages/${PRJ_NAME}"
            if [ -d "${python_path}" ]; then
                mkdir -p "${deb_tmp_dir}${ros_sys_path}/lib/${pyver}/dist-packages"
                cp -r "${python_path}" "${deb_tmp_dir}${ros_sys_path}/lib/${pyver}/dist-packages/"
                echo_info "复制Python文件完成 (${pyver})"
                break
            fi
        done

    else
        # ROS2文件复制逻辑
        echo_info "处理ROS2文件..."
        local ros2_pkg_dir="${install_dir}/${PRJ_NAME}"

        if [ ! -d "${ros2_pkg_dir}" ]; then
            echo_error "ROS2包目录不存在: ${ros2_pkg_dir}"
            exit 1
        fi

        # 1. 复制share目录
        if [ -d "${ros2_pkg_dir}/share" ]; then
            mkdir -p "${deb_tmp_dir}${ros_sys_path}/share"
            cp -r "${ros2_pkg_dir}/share/"* "${deb_tmp_dir}${ros_sys_path}/share/"
            echo_info "复制share目录(含ament_index)完成"
        else
            echo_warning "未找到ROS2 share目录: ${ros2_pkg_dir}/share"
        fi

        # 2. 复制include目录
        if [ -d "${ros2_pkg_dir}/include" ]; then
            mkdir -p "${deb_tmp_dir}${ros_sys_path}/include"
            cp -r "${ros2_pkg_dir}/include/"* "${deb_tmp_dir}${ros_sys_path}/include/"
            echo_info "复制include目录完成"
        else
            echo_warning "未找到ROS2 include目录: ${ros2_pkg_dir}/include"
        fi

        # 3. 复制lib目录
        if [ -d "${ros2_pkg_dir}/lib" ]; then
            mkdir -p "${deb_tmp_dir}${ros_sys_path}/lib"
            cp -r "${ros2_pkg_dir}/lib/"* "${deb_tmp_dir}${ros_sys_path}/lib/" 2>/dev/null || true
            echo_info "复制lib目录完成"
        fi

        # 4. Python路径
        local python_dir=$(find "${ros2_pkg_dir}" -name "python3.*" -type d 2>/dev/null | head -1)
        if [ -n "${python_dir}" ]; then
            local py_subdir=$(basename "${python_dir}")
            mkdir -p "${deb_tmp_dir}${ros_sys_path}/lib/${py_subdir}/site-packages"
            cp -r "${python_dir}/site-packages/"* "${deb_tmp_dir}${ros_sys_path}/lib/${py_subdir}/site-packages/" 2>/dev/null || true
            echo_info "复制Python文件完成 (${py_subdir})"
        else
            echo_warning "未找到ROS2 Python目录"
        fi
    fi

    # 生成/复制debian控制文件
    local control_file="${deb_tmp_dir}/DEBIAN/control"
    if [ -d "${PRJ_ROOT_PATH}/debian" ]; then
        cp -r "${PRJ_ROOT_PATH}/debian/"* "${deb_tmp_dir}/DEBIAN/" 2>/dev/null || true
        echo_info "复制debian控制文件完成"
    else
        # 生成默认control文件
        echo_info "生成默认DEBIAN control文件"
        cat > "${control_file}" << EOF
Package: ${DEB_FULL_NAME}
Version: ${PRJ_VERSION}
Architecture: ${SYSTEM_ARCH}
Maintainer: leador <leador@leador.com.cn>
Description: ${PRJ_DESC}
Depends: ros-${ROS_DISTRO}-std-msgs, ros-${ROS_DISTRO}-rosidl-default-runtime, ros-${ROS_DISTRO}-ament-cmake
Section: misc
Priority: optional
EOF
        # ROS1依赖调整
        if [ "${ROS_TYPE}" = "ros1" ]; then
            safe_sed_replace "ament-cmake" "catkin" "${control_file}"
            safe_sed_replace "rosidl-default-runtime" "roscpp" "${control_file}"
        fi
    fi

    # 生成ROS2环境脚本
    if [ "${ROS_TYPE}" = "ros2" ]; then
        generate_ros2_env_scripts "${deb_tmp_dir}"
    fi

    # 计算安装大小
    local deb_size=$(du -s -k --exclude=DEBIAN "${deb_tmp_dir}" 2>/dev/null | awk '{print $1}' || echo "1024")

    # 替换control文件中的占位符
    if [ -f "${control_file}" ]; then
        safe_sed_replace "__ARCHITECTURE__" "${SYSTEM_ARCH}" "${control_file}"
        safe_sed_replace "__PRJ_NAME__" "${DEB_FULL_NAME}" "${control_file}"
        safe_sed_replace "__PRJ_VERSION__" "${PRJ_VERSION}" "${control_file}"
        safe_sed_replace "__DEB_SIZE__" "${deb_size}" "${control_file}"
        safe_sed_replace "__PRJ_DESC__" "${PRJ_DESC}" "${control_file}"
    fi

    # 设置权限
    chmod 755 "${deb_tmp_dir}/DEBIAN" 2>/dev/null || true
    find "${deb_tmp_dir}/DEBIAN" -type f -exec chmod 755 {} \; 2>/dev/null || true

    echo_success "DEB包文件准备完成"
}

build_deb_package() {
    echo "======================================"
    echo "构建DEB包"
    echo "======================================"

    local deb_tmp_dir="${PRJ_ROOT_PATH}/deb_tmp"
    local deb_out_dir="${WORKSPACE_ROOT}/build_out/debs"
    local deb_name="${DEB_FULL_NAME}-${PRJ_VERSION}_${RUN_PLATFORM}.deb"
    local SYSTEM_ARCH=$(echo "${RUN_PLATFORM}" | awk -F '_' '{print $2}')

    # 确保输出目录存在
    mkdir -p "${deb_out_dir}" || {
        echo_error "无法创建DEB输出目录: ${deb_out_dir}"
        exit 1
    }

    echo_info "创建DEB包: ${deb_name}"
    echo_info "DEB包输出路径: ${deb_out_dir}/${deb_name}"
    # 构建deb包
    if ! fakeroot dpkg-deb -b "${deb_tmp_dir}" "${deb_out_dir}/${deb_name}" >/dev/null 2>&1; then
        echo_error "DEB包构建失败,请检查临时目录权限"
        return 1
    fi

    if [ ! -f "${deb_out_dir}/${deb_name}" ]; then
        echo_error "DEB包创建失败!"
        return 1
    fi

    echo_info "DEB包大小: $(du -h "${deb_out_dir}/${deb_name}" | cut -f1)"
    echo_info "DEB包已保存到: ${deb_out_dir}/${deb_name}"

    # 显示DEB包内容
    echo_info "DEB包内容预览:"
    if dpkg-deb -c "${deb_out_dir}/${deb_name}" 2>/dev/null | head -20; then
        :
    else
        echo_warning "无法预览DEB包内容"
    fi

    # 清理临时目录
    rm -rf "${deb_tmp_dir}"

    return 0
}

##############################################################################
# 源码打包函数
##############################################################################
build_source_tar() {
    echo "======================================"
    echo "打包源码"
    echo "======================================"

    # 源码包输出目录
    local src_out_dir="${WORKSPACE_ROOT}/build_out/pkg_release"
    local src_tar_name="${PRJ_NAME}_${PRJ_VERSION}_${ROS_TYPE}_${RUN_PLATFORM}.tar.gz"

    # 确保输出目录存在
    mkdir -p "${src_out_dir}" || {
        echo_error "无法创建源码包输出目录: ${src_out_dir}"
        exit 1
    }

    echo_info "创建源码包: ${src_tar_name}"
    cd "${PRJ_ROOT_PATH}" || exit 1

    # 创建排除文件列表
    local exclude_list=(
        "deb_tmp"
        "*.deb"
        "*.tar.gz"
        ".git"
        ".gitignore"
        ".vscode"
        "*.pyc"
        "__pycache__"
        "build"
        "build_out"
        "devel"
        "devel_isolated"
        "install"
        "install_isolated"
        "log"
        "*.swp"
        "*.swo"
        "CMakeLists.txt.bak"
        "package.xml.bak"
    )

    # 构建tar命令
    local tar_args=()
    for item in "${exclude_list[@]}"; do
        tar_args+=("--exclude=${item}")
    done

    tar czf "${src_out_dir}/${src_tar_name}" "${tar_args[@]}" .

    echo_info "源码包已保存到: ${src_out_dir}/${src_tar_name}"
    echo_info "源码包大小: $(du -h "${src_out_dir}/${src_tar_name}" | cut -f1)"
}

##############################################################################
# 主执行流程
##############################################################################
main() {
    # 注册退出清理函数
    trap cleanup_configs EXIT

    # 初始化ROS环境检测
    if ! check_ros_environment; then
        exit 1
    fi

    RUN_PLATFORM=$(get_system_info)

    echo_info "检测到ROS类型: ${ROS_TYPE}"
    echo_info "ROS发行版: ${ROS_DISTRO}"
    echo_info "运行平台: ${RUN_PLATFORM}"

    # 检查拆分配置文件是否存在
    check_split_configs

    echo_info "开始提取包信息..."
    # 提取包信息
    extract_package_info

    echo_info "开始查找工作空间根目录..."
    # 查找工作空间根目录
    WORKSPACE_ROOT=$(find_workspace_root)
    echo_info "工作空间根目录: ${WORKSPACE_ROOT}"

    # 验证工作空间根目录合法性
    if [ ! -d "${WORKSPACE_ROOT}" ]; then
        echo_error "工作空间根目录不存在: ${WORKSPACE_ROOT}"
        exit 1
    fi

    # 创建必要的目录结构
    mkdir -p "${WORKSPACE_ROOT}/install_isolated"
    mkdir -p "${WORKSPACE_ROOT}/install"
    mkdir -p "${WORKSPACE_ROOT}/build_out/debs"
    mkdir -p "${WORKSPACE_ROOT}/build_out/pkg_release"

    # 项目信息汇总
    echo "======================================"
    echo "项目信息汇总"
    echo "======================================"
    echo "项目名称: ${PRJ_NAME}"
    echo "项目版本: ${PRJ_VERSION}"
    echo "ROS类型: ${ROS_TYPE} (${ROS_DISTRO})"
    echo "运行平台: ${RUN_PLATFORM}"
    echo "工作空间: ${WORKSPACE_ROOT}"
    echo "DEB包名: ${DEB_FULL_NAME}"
    echo "描述: ${PRJ_DESC}"
    echo "DEB输出目录: ${WORKSPACE_ROOT}/build_out/debs"
    echo "源码输出目录: ${WORKSPACE_ROOT}/build_out/pkg_release"
    echo "======================================"

    # 1. 复制对应版本配置文件到项目根目录
    copy_ros_configs "${ROS_TYPE}"

    # 2. 版本检查
    version_check "${1:-}"

    # 3. 构建ROS包
    echo_info "开始构建ROS包..."
    run_build

    # 4. 准备DEB文件
    echo_info "准备DEB包文件..."
    prepare_deb_files

    # 5. 构建DEB包
    echo_info "构建DEB包..."
    if build_deb_package; then
        echo_success "DEB包构建成功"
    else
        echo_warning "DEB包构建失败,继续打包源码"
    fi

    # 6. 打包源码
    echo_info "打包源码..."
    build_source_tar

    echo "======================================"
    echo_success "所有构建任务完成!"
    echo "======================================"
    echo "工作空间根目录: ${WORKSPACE_ROOT}"
    echo "输出目录: ${WORKSPACE_ROOT}/build_out"
    if [ -f "${WORKSPACE_ROOT}/build_out/debs/${DEB_FULL_NAME}-${PRJ_VERSION}_${RUN_PLATFORM}.deb" ]; then
        echo "DEB包: ${WORKSPACE_ROOT}/build_out/debs/${DEB_FULL_NAME}-${PRJ_VERSION}_${RUN_PLATFORM}.deb"
    fi
    echo "源码包: ${WORKSPACE_ROOT}/build_out/pkg_release/${PRJ_NAME}_${PRJ_VERSION}_${ROS_TYPE}_${RUN_PLATFORM}.tar.gz"
    echo "======================================"
    echo_info "安装DEB包后请执行: source /opt/ros/${ROS_DISTRO}/setup.bash"
}

# 执行主函数
main "$@"
