"""Launch file for narrow-channel closed-loop simulation.

NOTE: This simulation node can run standalone under ROS2.
The original ROS1 launch also included ``mpc_decision_adapter`` (an ROS1-only
bridge from mpc_planner-main).  That dependency is **not** migrated here;
re-introduce it once mpc_planner-main is ported to ROS2.
"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from ament_index_python.packages import get_package_share_directory
import os


def generate_launch_description():
    default_config = os.path.join(
        get_package_share_directory('local_decision'),
        'config',
        'narrow_channel_closed_loop.yaml')

    return LaunchDescription([
        DeclareLaunchArgument(
            'config_file',
            default_value=default_config,
            description='Path to the simulation parameter YAML file'),
        DeclareLaunchArgument(
            'scenario_number',
            default_value='1',
            description='Scenario index (1-based, see narrow_channel_simulation.cpp)'),

        Node(
            package='local_decision',
            executable='narrow_channel_closed_loop_test',
            name='narrow_channel_closed_loop_test',
            output='screen',
            parameters=[
                LaunchConfiguration('config_file'),
                {'scenario_number': LaunchConfiguration('scenario_number')},
            ],
        ),
    ])
