"""独立旁路订阅实际感知消息，仅保存时间、ID 与数量。"""
import json

import rclpy
from rclpy.qos import qos_profile_sensor_data
from adapter.tad_ros_runtime import DetectedObjectArray, OccupancyGrid, PointCloud2, _CLOCK_ORIGIN_MS
from barrier import OUT, private


def observe():
    private()
    rclpy.init(args=[])
    node = rclpy.create_node('probe_barrier_observer')
    try:
        with (OUT / 'perception.jsonl').open('x') as stream:
            def write(topic, msg, value):
                stamp = msg.header.stamp
                ms = stamp.sec * 1000 + stamp.nanosec // 1000000 - _CLOCK_ORIGIN_MS
                print(json.dumps([ms, topic, value]), file=stream)

            node.create_subscription(DetectedObjectArray, '/perception/prediction/objects',
                lambda m: write('objects', m, [[o.id, len(o.predicted_trajectory)] for o in m.objects]),
                qos_profile_sensor_data)
            node.create_subscription(PointCloud2, '/segmented_cloud_pure',
                lambda m: write('cloud', m, m.width * m.height), qos_profile_sensor_data)
            node.create_subscription(OccupancyGrid, '/occupancy_grid',
                lambda m: write('grid', m, m.data.count(100)), qos_profile_sensor_data)
            while not (OUT / 'observer.stop').exists():
                rclpy.spin_once(node, timeout_sec=.2)
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    observe()
