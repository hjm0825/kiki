import os
from datetime import datetime
from launch import LaunchDescription
from launch_ros.actions import Node
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from ament_index_python.packages import get_package_share_directory

def generate_launch_description():
    # 调试使能参数
    debug_enable_1_arg = DeclareLaunchArgument(
        'debug_enable_1',
        default_value='0',
        description='1=屏蔽move_base接口用内部仿真替代, 0=使用真实move_base接口'
    )
    debug_enable_2_arg = DeclareLaunchArgument(
        'debug_enable_2',
        default_value='0',
        description='1=屏蔽传感器接口用内部仿真替代, 0=使用真实传感器接口'
    )

    # 获取包路径
    pkg_share = get_package_share_directory('local_path_planner')
    config_dir = os.path.join(pkg_share, 'config')

    # 定义四个 YAML 配置文件路径
    vehicle_yaml = os.path.join(config_dir, 'vehicle.yaml')
    gridmap_yaml = os.path.join(config_dir, 'gridmap_generator.yaml')
    lidar_yaml = os.path.join(config_dir, 'lidar.yaml')
    control_yaml = os.path.join(config_dir, 'control.yaml')

    log_format = '[{severity}] [{time}] [{name}:{line_number}]: {message}'

    local_path_planner_node = Node(
        package='local_path_planner',
        executable='local_path_planner',
        name='local_path_planner',
        output='both',
        emulate_tty=True,
        parameters=[
            # 1. 先加载四个 YAML 文件（顺序无影响）
            vehicle_yaml,
            gridmap_yaml,
            lidar_yaml,
            control_yaml,
            # 2. 再补充命令行可覆盖的调试参数
            {
                'debug_enable_1': LaunchConfiguration('debug_enable_1'),
                'debug_enable_2': LaunchConfiguration('debug_enable_2'),
            }
        ],
        arguments=['--ros-args', '--log-level', 'info'],
        additional_env={
            'RCUTILS_CONSOLE_OUTPUT_FORMAT': log_format,
            'RCUTILS_CONSOLE_STDOUT_LINE_BUFFERED': '1',
        }
    )

    return LaunchDescription([
        debug_enable_1_arg,
        debug_enable_2_arg,
        local_path_planner_node,
    ])