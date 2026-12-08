#!/bin/bash

# 获取脚本所在目录
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PACKAGE_XML="$SCRIPT_DIR/package.xml"

cd "$SCRIPT_DIR"
cp "$SCRIPT_DIR/package/package_ros2.xml" "$PACKAGE_XML"
cp "$SCRIPT_DIR/cmake/CMakeLists_ros2.txt" "$SCRIPT_DIR/CMakeLists.txt"

# 从 package.xml 获取包名和版本
PACKAGE_NAME=$(grep "<name>" "$PACKAGE_XML" | head -1 | sed -n 's/.*<name>\([^<]*\)<\/name>.*/\1/p' | xargs)
VERSION=$(grep "<version>" "$PACKAGE_XML" | head -1 | sed -n 's/.*<version>\([^<]*\)<\/version>.*/\1/p' | xargs)
DESCRIPTION=$(grep "<description>" "$PACKAGE_XML" | head -1 | sed -n 's/.*<description>\([^<]*\)<\/description>.*/\1/p' | xargs)
MAINTAINER_EMAIL=$(grep "maintainer email" "$PACKAGE_XML" | head -1 | sed -n 's/.*email="\([^"]*\)".*/\1/p')

# 从 export 中读取 deb 依赖
DEPENDS=$(grep "<deb_depend>" "$PACKAGE_XML" | sed -n 's/.*<deb_depend>\([^<]*\)<\/deb_depend>.*/\1/p' | xargs | tr '\n' ' ' | sed 's/  */ /g' | sed 's/^ //;s/ $//' | sed 's/ /, /g')

# 检测 CPU 架构
detect_architecture() {
    ARCH=$(uname -m)
    case "$ARCH" in
        x86_64)
            echo "amd64"
            ;;
        aarch64)
            echo "arm64"
            ;;
        armv7l|armv6l)
            echo "armhf"
            ;;
        *)
            echo "unknown"
            return 1
            ;;
    esac
}

ARCHITECTURE=$(detect_architecture)

# 检测 Ubuntu 发行版本
detect_ubuntu_distro() {
    # 首先尝试使用 lsb_release 命令
    if command -v lsb_release &> /dev/null; then
        distro=$(lsb_release -cs 2>/dev/null)
        if [ -n "$distro" ]; then
            echo "$distro"
            return 0
        fi
    fi

    # 从 /etc/os-release 文件读取
    if [ -f "/etc/os-release" ]; then
        distro=$(grep "^VERSION_CODENAME=" /etc/os-release | cut -d'=' -f2 | tr -d '"')
        if [ -n "$distro" ]; then
            echo "$distro"
            return 0
        fi
    fi

    echo "unknown"
    return 1
}

UBUNTU_DISTRO=$(detect_ubuntu_distro)

# 检测 ROS2 版本
detect_ros2_distro() {
    # 首先尝试从环境变量获取
    if [ -n "$ROS_DISTRO" ]; then
        echo "$ROS_DISTRO"
        return 0
    fi

    # 从 setup.bash 源文件中获取
    if [ -f "/opt/ros/*/setup.bash" ]; then
        # 查找 /opt/ros/ 下有效的 ROS2 安装目录
        for dir in /opt/ros/*/; do
            distro=$(basename "$dir")
            if [ -f "$dir/setup.bash" ]; then
                echo "$distro"
                return 0
            fi
        done
    fi

    # 默认返回 humble（向后兼容）
    echo "humble"
    return 1
}

ROS2_DISTRO=$(detect_ros2_distro)
ROS2_INSTALL="/opt/ros/$ROS2_DISTRO"

echo "检测到 ROS2 版本: $ROS2_DISTRO"
echo "检测到 Ubuntu 发行版本: $UBUNTU_DISTRO"
echo "检测到 CPU 架构: $ARCHITECTURE"
echo "包名: $PACKAGE_NAME"
echo "版本: $VERSION"

# 将下划线转换为短横线用于 deb 包名
DEB_PACKAGE_NAME=ros-${ROS2_DISTRO}-leador-$(echo "$PACKAGE_NAME" | tr '_' '-')
echo "deb 包名: $DEB_PACKAGE_NAME"

# 通过向上查找 src 目录来定位工作空间
WORKSPACE_DIR="$SCRIPT_DIR"
while [ "$WORKSPACE_DIR" != "/" ]; do
    if [ -d "$WORKSPACE_DIR/src" ] && [ -f "$WORKSPACE_DIR/src/COLCON_IGNORE" ] || [ ! -f "$WORKSPACE_DIR/.ros" ]; then
        # 检查是否是 ROS2 工作空间（有 src 目录且其中有多个包，或者有 colcon 工具链文件）
        if [ -d "$WORKSPACE_DIR/build" ] || [ -d "$WORKSPACE_DIR/install" ] || [ -d "$WORKSPACE_DIR/log" ]; then
            # 检查 src 是否是当前目录的子目录
            if [[ "$SCRIPT_DIR" == "$WORKSPACE_DIR/src"* ]]; then
                break
            fi
        fi
    fi
    # 继续向上查找
    WORKSPACE_DIR="$(dirname "$WORKSPACE_DIR")"
done

# 如果没找到工作空间，使用默认方法（假设是标准 ROS2 工作空间结构）
if [ ! -d "$WORKSPACE_DIR/build" ] && [ ! -d "$WORKSPACE_DIR/install" ]; then
    # 备用方法：从当前脚本目录向上找，直到找到包含 src 的目录
    WORKSPACE_DIR="$SCRIPT_DIR"
    while [ "$WORKSPACE_DIR" != "/" ]; do
        if [ -d "$WORKSPACE_DIR/src" ]; then
            WORKSPACE_DIR="$WORKSPACE_DIR"
            break
        fi
        WORKSPACE_DIR="$(dirname "$WORKSPACE_DIR")"
    done
fi

echo "工作空间: $WORKSPACE_DIR"
INSTALL_DIR="$WORKSPACE_DIR/install/$PACKAGE_NAME"

# 进入工作空间
cd "$WORKSPACE_DIR"

# 编译
echo "正在编译 $PACKAGE_NAME..."
pwd
SETUP_BASH="$WORKSPACE_DIR/install/setup.bash"
source "$ROS2_INSTALL/setup.bash"
if [ -f "$SETUP_BASH" ]; then
    echo "SETUP_BASH: $SETUP_BASH"
    source "$SETUP_BASH"
fi
pwd
echo "cmd: colcon build --packages-select $PACKAGE_NAME --event-handlers console_direct+ --cmake-args -Wno-dev"
colcon build --packages-select "$PACKAGE_NAME" --event-handlers console_direct+ --cmake-args -Wno-dev

if [ $? -ne 0 ]; then
    echo "编译失败！"
    exit 1
fi

echo "编译成功！"

# 打包为 deb
echo "开始打包为 deb..."

DEB_DIR="$SCRIPT_DIR/deb_tmp"
mkdir -p "$DEB_DIR"

DEB_NAME="${DEB_PACKAGE_NAME}-${VERSION}_${UBUNTU_DISTRO}_${ARCHITECTURE}.deb"
DEB_PATH="$SCRIPT_DIR/$DEB_NAME"

# 创建 deb 目录结构
rm -rf "$DEB_DIR"
mkdir -p "$DEB_DIR/DEBIAN"
mkdir -p "$DEB_DIR/$ROS2_INSTALL"

# 拷贝 debian 目录中的脚本文件（preinst, postinst, prerm, postrm）
if [ -d "$SCRIPT_DIR/debian" ]; then
    echo "检测到 debian 目录，正在拷贝脚本文件..."
    for file in preinst postinst prerm postrm; do
        if [ -f "$SCRIPT_DIR/debian/$file" ]; then
            cp "$SCRIPT_DIR/debian/$file" "$DEB_DIR/DEBIAN/$file"
            echo "  拷贝 $file"
        fi
    done
fi

# 拷贝整个 install 目录（包含 lib, include, share, local 等）
if [ -d "$INSTALL_DIR" ]; then
    cp -r "$INSTALL_DIR"/* "$DEB_DIR/$ROS2_INSTALL/"
fi

# 创建 control 文件
cat > "$DEB_DIR/DEBIAN/control" <<EOF
Package: $DEB_PACKAGE_NAME
Version: $VERSION
Section: misc
Priority: optional
Architecture: $ARCHITECTURE
Maintainer: $MAINTAINER_EMAIL
Description: $DESCRIPTION
Depends: $DEPENDS
EOF

# 计算安装大小
INSTALLED_SIZE=$(du -sx "$DEB_DIR" | cut -f1)
echo "Installed-Size: $INSTALLED_SIZE" >> "$DEB_DIR/DEBIAN/control"

# 生成 deb 包
echo "control 文件内容:"
cat "$DEB_DIR/DEBIAN/control"
echo "deb包目录结构:"
tree "$DEB_DIR"
fakeroot dpkg-deb --build "$DEB_DIR" "$DEB_PATH"

if [ $? -eq 0 ]; then
    echo "打包成功！"
    DEBS_PATH="$WORKSPACE_DIR/build_out/debs"
    mkdir -p "$DEBS_PATH"
    mv "$DEB_PATH" "$DEBS_PATH/"
    rm -rf "$DEB_DIR"
    echo "deb 包路径: $DEBS_PATH/$DEB_NAME.deb"
else
    echo "打包失败！"
    exit 1
fi
