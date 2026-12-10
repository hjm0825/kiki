"""Launch the real S5 route, decision, and local-planning chain."""

import math
from pathlib import Path

import yaml
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction, SetEnvironmentVariable
from launch.substitutions import LaunchConfiguration
from launch.substitutions import PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare
from launch_ros.parameter_descriptions import ParameterValue


def _share(package, *parts):
    return PathJoinSubstitution([FindPackageShare(package), *parts])


def launch_nodes(context):
    vehicle_file = LaunchConfiguration('vehicle_spec').perform(context)
    spec = yaml.safe_load(Path(vehicle_file).read_text())
    dims, envelope = spec['dimensions'], spec['envelope_m']
    common = {'vehicle.wheel_base': dims['wheelbase_m'],
              'vehicle.chassis_length': dims['length_m'], 'vehicle.chassis_width': dims['width_m']}
    move_geometry = dict(common, **{'vehicle.rear_overhang': envelope['rear'],
                                     'vehicle.front_overhang': envelope['front'] - dims['wheelbase_m']})
    local_geometry = dict(common, **{'vehicle.vehicle_width': dims['width_m'],
                                     'vehicle.vehicle_length': dims['length_m'],
                                     'control.max_steering': math.radians(spec['equivalent_front_steer_limit_deg']),
                                     'vehicle.base_link2back': envelope['rear']})
    map_file = LaunchConfiguration("map_file")
    log_root = LaunchConfiguration("log_root")
    scene_epoch = LaunchConfiguration("scene_epoch")
    overrides = _share(
        "p1_planning", "config", "planning.yaml"
    )

    health_remappings = [("/diagnostics/module_health", "/sim/module_health")]
    gp_remappings = health_remappings + [
        ("/planning/compute_route", "/callroutepath"),
        ("/planning/optimize_waypoints", "/calltsppath"),
        ("/map/get_route_map", "/callroutemap"),
        ("/planning/decision/free_path_request", "/callfreepath"),
        ("/perception/obstacle_cloud", "/segmented_cloud_pure"),
        ("/planning/obstacle_cloud", "/planner_cloud"),
    ]

    return [
        SetEnvironmentVariable("ROS_LOG_DIR", log_root),
        Node(
            remappings=health_remappings,
            package="route_map_server",
            executable="route_map_server",
            name="route_map_server",
            output="screen",
            parameters=[{
                "use_sim_time": True,
                "continuously_pub_map": True,
                "map_name": "business",
                "map_file": map_file,
            }],
        ),
        Node(
            remappings=gp_remappings,
            package="route_planner",
            executable="route_planner_node",
            name="route_planner_node",
            output="screen",
            parameters=[
                _share(
                    "route_planner", "config", "route_planner_params.yaml"
                ),
                overrides,
                {
                    "route_planner.glog_dir": log_root,
                    "diagnostics.scene_epoch": ParameterValue(scene_epoch, value_type=int),
                },
            ],
        ),
        Node(
            remappings=health_remappings,
            package="move_base",
            executable="move_base",
            name="move_base",
            output="screen",
            parameters=[
                _share("move_base", "config", "move_base_params.yaml"),
                overrides, move_geometry,
            ],
        ),
        Node(
            remappings=health_remappings,
            package="local_path_planner",
            executable="local_path_planner",
            name="local_path_planner",
            output="screen",
            parameters=[
                _share(
                    "local_path_planner", "config", "vehicle.yaml"
                ),
                _share(
                    "local_path_planner", "config", "gridmap_generator.yaml"
                ),
                _share("local_path_planner", "config", "lidar.yaml"),
                _share("local_path_planner", "config", "control.yaml"),
                overrides, local_geometry,
            ],
        ),
        Node(
            remappings=health_remappings,
            package="local_decision",
            executable="local_decision_node",
            name="local_decision_node",
            output="screen",
            arguments=[["--glog_dir:=", log_root, "/local_decision_"]],
            parameters=[
                _share("local_decision", "config", "local_decision.yaml"),
                overrides,
                {"use_sim_time": True},
            ],
        ),
    ]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('map_file'),
        DeclareLaunchArgument('log_root'),
        DeclareLaunchArgument('vehicle_spec'),
        DeclareLaunchArgument('scene_epoch', default_value='0'),
        OpaqueFunction(function=launch_nodes),
    ])
