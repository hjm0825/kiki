"""Exercise the installed bridge's ROS endpoints and startup-only parameter."""

import os
from pathlib import Path
import signal
import subprocess
import time

from ament_index_python.packages import get_package_prefix
import pytest
import rclpy
from rclpy.executors import SingleThreadedExecutor
from rcl_interfaces.msg import Parameter, ParameterType, ParameterValue
from rcl_interfaces.srv import GetParameters, SetParameters


PUBLISHERS = {
    '/vehicle/state', '/planning/global_path', '/map/road_width_context',
    '/map/map_element_context', '/environment/context', '/perception/obstacle_map',
    '/perception/obstacles', '/planning/local_planner_status',
}
SUBSCRIPTIONS = {
    '/occupancy_grid', '/perception/prediction/objects',
    '/local_decision/local_decision_frame', '/local_decision/local_scene_status',
}


@pytest.mark.parametrize('disabled', [True, False])
def test_bridge_endpoints_and_read_only_setting(tmp_path, monkeypatch, disabled):
    # Isolate this finite, task-free process from any live simulation domain.
    monkeypatch.setenv('ROS_DOMAIN_ID', str(201 + os.getpid() % 10))
    monkeypatch.setenv('ROS_LOCALHOST_ONLY', '1')
    monkeypatch.setenv('ROS_LOG_DIR', str(tmp_path / 'ros-log'))
    context = rclpy.context.Context()
    rclpy.init(context=context)
    executor = SingleThreadedExecutor(context=context)
    node = rclpy.create_node('bridge_probe', context=context)
    executor.add_node(node)
    name = 'bridge_disabled' if disabled else 'bridge_default'
    prefix = Path(get_package_prefix('move_base')).resolve()
    assert prefix == Path(os.environ['MOVE_BASE_EXPECTED_PREFIX']).resolve()
    binary = prefix / 'lib/move_base/move_base'
    args = [str(binary), '--ros-args', '-r', '__node:=' + name]
    if disabled:
        args += ['-p', 'local_decision_bridge.enabled:=false']
    forced_exit = False
    with (tmp_path / 'move-base.log').open('w') as log:
        process = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT)
        try:
            getter = node.create_client(GetParameters, '/' + name + '/get_parameters')
            setter = node.create_client(SetParameters, '/' + name + '/set_parameters')
            assert getter.wait_for_service(timeout_sec=12), 'node did not initialize'
            future = getter.call_async(GetParameters.Request(
                names=['local_decision_bridge.enabled']))
            executor.spin_until_future_complete(future, timeout_sec=5)
            assert future.done() and future.result().values[0].bool_value == (not disabled)

            # Discovery must include the original chain before asserting absence.
            deadline = time.monotonic() + 5
            while True:
                pubs = dict(node.get_publisher_names_and_types_by_node(name, '/'))
                subs = dict(node.get_subscriber_names_and_types_by_node(name, '/'))
                original = '/local_planner/planning_input' in pubs and \
                    '/local_planner/planning_result' in subs
                complete = original and (disabled or (
                    PUBLISHERS <= pubs.keys() and SUBSCRIPTIONS <= subs.keys()))
                if complete or time.monotonic() >= deadline:
                    break
                executor.spin_once(timeout_sec=0.1)
            assert original, 'original static decision endpoints disappeared'
            if disabled:
                assert not PUBLISHERS.intersection(pubs)
                assert not SUBSCRIPTIONS.intersection(subs)
                # Give asynchronous DDS graph updates a bounded observation window.
                until = time.monotonic() + 2
                while time.monotonic() < until:
                    executor.spin_once(timeout_sec=0.1)
                    observed_pubs = dict(node.get_publisher_names_and_types_by_node(name, '/'))
                    observed_subs = dict(node.get_subscriber_names_and_types_by_node(name, '/'))
                    assert not PUBLISHERS.intersection(observed_pubs)
                    assert not SUBSCRIPTIONS.intersection(observed_subs)
            else:
                assert PUBLISHERS <= pubs.keys()
                assert SUBSCRIPTIONS <= subs.keys()

            assert setter.wait_for_service(timeout_sec=3)
            future = setter.call_async(SetParameters.Request(parameters=[Parameter(
                name='local_decision_bridge.enabled',
                value=ParameterValue(type=ParameterType.PARAMETER_BOOL,
                                     bool_value=disabled))]))
            executor.spin_until_future_complete(future, timeout_sec=5)
            assert future.done() and not future.result().results[0].successful
            assert process.poll() is None
        finally:
            if process.poll() is None:
                process.send_signal(signal.SIGINT)
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    forced_exit = True
                    process.kill()
                    process.wait(timeout=3)
            executor.remove_node(node)
            executor.shutdown()
            node.destroy_node()
            context.shutdown()
        assert not forced_exit, 'owned move_base process failed to stop normally'
        assert process.returncode == 0, (tmp_path / 'move-base.log').read_text()[-4000:]
