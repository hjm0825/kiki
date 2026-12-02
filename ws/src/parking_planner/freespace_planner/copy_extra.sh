#!/bin/bash
set -e  # 遇到错误立即退出,避免后续无效操作

# 函数:获取当前ROS版本(自适应逻辑)
get_ros_version() {
    # 1. 优先从环境变量获取(最可靠,ROS环境通常会设置)
    if [ -n "$ROS_DISTRO" ]; then
        echo "$ROS_DISTRO"
        return 0
    fi

    # 2. 环境变量未设置时,从/opt/ros/目录下查找已安装的ROS版本
    ros_dirs=$(ls -d /opt/ros/* 2>/dev/null | wc -l)
    if [ "$ros_dirs" -eq 1 ]; then
        # 若/opt/ros/下只有一个目录,默认它就是当前ROS版本
        ls -d /opt/ros/* | xargs -n1 basename
        return 0
    elif [ "$ros_dirs" -eq 0 ]; then
        echo "error: 未检测到ROS安装(/opt/ros/下无目录)" >&2
        return 1
    else
        echo "error: /opt/ros/下存在多个ROS版本,请设置ROS_DISTRO环境变量指定版本" >&2
        return 1
    fi
}

# 主逻辑
main() {
    # 1. 获取ROS版本
    ROS_VERSION=$(get_ros_version)
    if [ $? -ne 0 ]; then
        echo "获取ROS版本失败,退出脚本" >&2
        exit 1
    fi
    echo "检测到当前ROS版本:$ROS_VERSION"

    # 2. 定义源文件和动态目标路径
    # 源文件路径(保持原逻辑,使用CATKIN_ROOT_PATH和INSTALL_TYPE)
    SRC_FILE="$CATKIN_ROOT_PATH/${INSTALL_TYPE}/lib/libauto_pursuit_local_planner.so"
    # 目标路径(基于检测到的ROS版本动态生成)
    # 注意:deb_tmp是打包临时目录,需模拟系统中的ROS路径
    DEST_DIR="deb_tmp/opt/ros/$ROS_VERSION/lib"
    DEST_FILE="$DEST_DIR/libauto_pursuit_local_planner.so"

    # 3. 校验源文件是否存在
    if [ ! -f "$SRC_FILE" ]; then
        echo "错误:源文件不存在 $SRC_FILE" >&2
        exit 1
    fi

    # 4. 创建目标目录(关键:确保路径存在,避免复制失败)
    echo "创建目标目录:$DEST_DIR"
    mkdir -p "$DEST_DIR"  # -p确保父目录不存在时自动创建

    # 5. 执行复制操作
    echo "复制文件:$SRC_FILE -> $DEST_FILE"
    cp -f "$SRC_FILE" "$DEST_FILE"  # -f强制覆盖已存在文件

    echo "文件复制完成"
}

# 执行主逻辑
main
