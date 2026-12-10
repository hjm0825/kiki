"""Start this release's sole trajectory tracker."""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('task_id'),
        DeclareLaunchArgument('scene_epoch'),
        Node(package='c1_control', executable='tracker', output='screen',
             parameters=[PathJoinSubstitution([FindPackageShare('c1_control'), 'config', 'control.yaml']),
                         {'use_sim_time': True,
                          'task_id': ParameterValue(LaunchConfiguration('task_id'), value_type=str),
                          'scene_epoch': ParameterValue(LaunchConfiguration('scene_epoch'), value_type=int)}])
    ])
