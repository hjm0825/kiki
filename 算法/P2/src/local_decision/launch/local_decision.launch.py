from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from ament_index_python.packages import get_package_share_directory
import os


def generate_launch_description():
    default_config = os.path.join(
        get_package_share_directory('local_decision'),
        'config',
        'local_decision.yaml')

    return LaunchDescription([
        DeclareLaunchArgument(
            'visualization_enabled', default_value='true',
            description='Publish dynamic decision base_link markers'),
        DeclareLaunchArgument(
            'config_file',
            default_value=default_config,
            description='Path to the ROS2 parameter YAML file'),
        DeclareLaunchArgument(
            'node_name',
            default_value='local_decision_node',
            description='ROS2 node name'),
        DeclareLaunchArgument(
            'glog_dir',
            default_value='',
            description='glog log file prefix (empty = /opt/leador/logs/YYYYMMDD/local_decision/local_decision_)'),

        Node(
            package='local_decision',
            executable='local_decision_node',
            name=LaunchConfiguration('node_name'),
            output='screen',
            parameters=[LaunchConfiguration('config_file'), {
                'dynamic_decision.visualization.enabled': ParameterValue(
                    LaunchConfiguration('visualization_enabled'), value_type=bool)
            }],
            arguments=[['--glog_dir:=', LaunchConfiguration('glog_dir')]],
        ),
    ])
