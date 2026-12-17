"""仅用于私有域。用运行节点的服务和消息核对取证边界。"""
import json
from pathlib import Path
import sys
import time

import rclpy
from rclpy.parameter import parameter_value_to_python
from rclpy.qos import qos_profile_sensor_data
from rcl_interfaces.srv import GetParameters, ListParameters
from geometry_msgs.msg import PointStamped
from rosidl_runtime_py.convert import message_to_ordereddict
from adapter.tad_ros_runtime import (TadRosRuntime, DetectedObjectArray, Clock, AppliedControl,
                                     ControlCommand, LocalDecisionFrameMsg, _CLOCK_ORIGIN_MS)


def parameter_call(node, target, service, name, **kwargs):
    client = node.create_client(service, '/' + target + '/' + name)
    try:
        if not client.wait_for_service(timeout_sec=2):
            raise RuntimeError(target + '/' + name)
        future = client.call_async(service.Request(**kwargs))
        rclpy.spin_until_future_complete(node, future, timeout_sec=4)
        if not future.done():
            raise TimeoutError(target + '/' + name)
        return future.result()
    finally:
        node.destroy_client(client)


def parameters(node):
    values = {}
    for target in ('route_map_server', 'route_planner_node', 'move_base', 'local_path_planner',
                   'local_decision_node', 'c1_control'):
        names = sorted(parameter_call(node, target, ListParameters, 'list_parameters').result.names)
        actual = parameter_call(node, target, GetParameters, 'get_parameters', names=names).values
        assert len(names) == len(actual) and names
        values[target] = {n: parameter_value_to_python(v) for n, v in zip(names, actual)}
    return values


def counterexample(node):
    topic = '/perception/prediction/objects'
    runtime = TadRosRuntime.__new__(TadRosRuntime)
    runtime.perception_sample = None
    pub = node.create_publisher(DetectedObjectArray, topic, 1)
    node.create_subscription(DetectedObjectArray, topic, runtime._read_perception, 1)
    msg = DetectedObjectArray()
    msg.header.stamp.sec = 2
    msg.header.frame_id = 'only_s'
    deadline = time.monotonic() + 4
    while runtime.perception_sample is None and time.monotonic() < deadline:
        pub.publish(msg)
        rclpy.spin_once(node, timeout_sec=.1)
    readers = [i.node_name for i in node.get_subscriptions_info_by_topic(topic)]
    assert readers == [node.get_name()] and runtime.perception_sample['frame'] == 'only_s'
    return dict(readers=readers, perception_rx=runtime.perception_sample, p1_consumption=None)


def observe(node, out):
    clock = -1
    events = []
    pubs = {op: node.create_publisher(PointStamped, '/ui/' + op, 10) for op in ('pause', 'continue')}

    def tick(msg):
        nonlocal clock
        clock = msg.clock.sec * 1000 + msg.clock.nanosec // 1000000 - _CLOCK_ORIGIN_MS

    node.create_subscription(Clock, '/clock', tick, qos_profile_sensor_data)
    with (out / 'observed.jsonl').open('w') as stream:
        def put(kind, payload):
            print(json.dumps([clock, kind, payload]), file=stream)

        def decision(msg):
            ctx = msg.obstacle_map_context
            put('LD', [msg.header.seq, msg.header.timestamp, ctx.obstacle_map_valid,
                       ctx.width, ctx.height, len(ctx.occupancy_grid),
                       msg.obstacle_analysis.highest_risk_obstacle_id])

        node.create_subscription(LocalDecisionFrameMsg, '/local_decision/local_decision_frame',
                                 decision, qos_profile_sensor_data)
        for cls, topic in [(ControlCommand, '/sim/control_cmd'), (AppliedControl, '/sim/applied_control')]:
            node.create_subscription(cls, topic, lambda m, key=topic: put(key, message_to_ordereddict(m)),
                                     qos_profile_sensor_data)
        deadline = time.monotonic() + 70
        captured = False
        while clock < 13500:
            if time.monotonic() > deadline:
                raise TimeoutError(clock)
            rclpy.spin_once(node, timeout_sec=.1)
            if not captured and clock >= 3100:
                data = parameters(node)
                (out / 'parameters.json').write_text(json.dumps(data, ensure_ascii=False, sort_keys=True,
                                                                 default=list, indent=2))
                captured = True
            for op, when in [('pause', 6000), ('continue', 10000)]:
                if clock >= when and op not in dict(events):
                    assert pubs[op].get_subscription_count() > 0
                    pubs[op].publish(PointStamped())
                    events.append((op, clock))
    topics = {}
    for topic in ['/chassis/odom', '/pose', '/chassis_info', '/json_route_map', '/occupancy_grid',
                  '/segmented_cloud_pure', '/perception/prediction/objects', '/ui/traffic_state',
                  '/ui/traffic_state/reply', '/crosscheck_control', '/sim/control_cmd',
                  '/sim/applied_control', '/trajectory_infos', '/local_decision/local_decision_frame',
                  '/sim/task_context', '/sim/control_lease', '/sim/vehicle_geometry']:
        topics[topic] = dict(pub=sorted(i.node_name for i in node.get_publishers_info_by_topic(topic)),
                             sub=sorted(i.node_name for i in node.get_subscriptions_info_by_topic(topic)))
    return dict(events=events, topics=topics)


if __name__ == '__main__':
    dest = Path(sys.argv[1])
    rclpy.init(args=[])
    probe_node = rclpy.create_node('s_readback')
    try:
        result = counterexample(probe_node) if sys.argv[2] == 'self' else observe(probe_node, dest.parent)
        dest.write_text(json.dumps(result, ensure_ascii=False))
    finally:
        probe_node.destroy_node()
        rclpy.shutdown()
