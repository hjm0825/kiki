import os
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    # 获取包路径
    pkg_dir = get_package_share_directory('move_base')

    # 默认参数文件路径
    default_params_file = os.path.join(pkg_dir, 'config', 'move_base_params.yaml')

    # 声明 launch 参数
    params_file_arg = DeclareLaunchArgument(
        'params_file',
        default_value=default_params_file,
        description='move_base 节点的参数文件路径'
    )

    log_level_arg = DeclareLaunchArgument(
        'log_level',
        default_value='info',
        description='日志级别 (debug, info, warn, error, fatal)'
    )

    # move_base 节点
    move_base_node = Node(
        package='move_base',
        executable='move_base',
        name='move_base',
        output='screen',
        parameters=[LaunchConfiguration('params_file')],
        arguments=['--ros-args', '--log-level', LaunchConfiguration('log_level')],
    )

    return LaunchDescription([
        params_file_arg,
        log_level_arg,
        move_base_node,
    ])
