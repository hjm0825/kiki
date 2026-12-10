import os
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch_ros.actions import Node

def generate_launch_description():
    pkg_share = get_package_share_directory('route_planner')
    
    # YAML 参数文件路径
    params_file = os.path.join(pkg_share, 'config', 'route_planner_params.yaml')

    # 1. route_planner_node 节点
    route_planner_node = Node(
        package='route_planner',
        executable='route_planner_node',
        output='screen',
        parameters=[params_file]   # 从同一 YAML 加载参数
    )

    return LaunchDescription([
        route_planner_node,
    ])