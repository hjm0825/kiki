"""Isolated ROS parameter test fixture. Never register as a planning or control module."""
import json
from pathlib import Path
import time

import rclpy
from rclpy.executors import SingleThreadedExecutor
from rclpy.parameter import Parameter
from rosgraph_msgs.msg import Clock

from adapter.tuning import Tuning
from adapter.traffic_permits import ORIGIN_MS


def exercise(node, target):
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    executor.add_node(target)
    clock = node.create_publisher(Clock, '/clock', 10)
    key = 'tuning_fixture/gain'
    target.declare_parameter('gain', 1.)
    rule = dict(effect='conditional', condition='静止时', limits=dict(gt=0))
    member = dict(identity=dict(version='fixture'), values={key:1.}, rules={key:rule})
    engine = Tuning(node, 'test', 1, dict(ego='Ego_001', planning=dict(rules={}), control=member), True)
    request = dict(event='test', at_ms=0, scene_epoch=1,
                   tune=dict(role='control', version='fixture', key=key, value=2.))
    pending = engine.step(50, True, [request], .3)
    assert pending['events'][0]['status'] == 'waiting_condition' and target.get_parameter('gain').value == 1.
    timestamp = (100 + ORIGIN_MS)*1000000
    deadline = time.monotonic()+5
    while target.get_clock().now().nanoseconds != timestamp or not engine.transport.unique(key):
        if time.monotonic() > deadline:
            raise RuntimeError('测试域模拟时钟或参数节点没有就绪')
        msg = Clock()
        msg.clock.sec, msg.clock.nanosec = divmod(timestamp,10**9)
        clock.publish(msg)
        executor.spin_once(timeout_sec=.01)
    sent = engine.step(100, True, [], 0.)
    assert sent['events'][0]['sent_ms'] == 100, sent
    def spin():
        end = time.monotonic()+.25
        while time.monotonic() < end:
            executor.spin_once(timeout_sec=.01)
    spin()
    ack = engine.step(150, True, [], 0.)
    assert ack['latest'][0]['effective_ms'] is None
    spin()
    final = engine.step(200, True, [], 0.)
    assert final['latest'][0]['effective_ms'] == 100 and target.get_parameter('gain').value == 2., final
    executor.shutdown()
    return [s['latest'][0] for s in (pending, sent, ack, final)]


if __name__ == '__main__':
    rclpy.init()
    node = rclpy.create_node('tuning_reader')
    target = rclpy.create_node('tuning_fixture', parameter_overrides=[Parameter('use_sim_time',value=True)])
    try:
        Path('../ros-tuning.json').write_text(json.dumps(exercise(node,target), ensure_ascii=False))
    finally:
        target.destroy_node()
        node.destroy_node()
        rclpy.shutdown()
