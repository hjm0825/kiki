"""在隔离域启动实际 P1 地图服务，读回本次试验用图。"""
import json
import signal
from pathlib import Path
import subprocess
import sys
import time

import rclpy
from sta_nav_msgs.msg import GeometryGraph


def readback(source):
    executable = Path('runs/tad-sim/modules/P1_Planning/install/lib/route_map_server/route_map_server')
    rclpy.init(args=[])
    node = rclpy.create_node('straight_probe')
    received = []
    node.create_subscription(GeometryGraph, '/json_route_map', received.append, 1)
    try:
        with subprocess.Popen([executable, '--ros-args', '-p', 'map_file:=' + str(source)]) as child:
            try:
                deadline = time.monotonic() + 15
                while not received and time.monotonic() < deadline and child.poll() is None:
                    rclpy.spin_once(node, timeout_sec=.2)
                if not received:
                    raise RuntimeError('未收到 P1 地图服务输出')
                msg = received[0]
                return dict(nodes={n.id: [n.point.x, n.point.y] for n in msg.nodes},
                            edges=[dict(id=e.id, start=e.start_id, end=e.end_id,
                                        width=e.limit.lanewidth, roadwidth=e.roadwidth,
                                        left=e.limit.left_lanenum, right=e.limit.right_lanenum,
                                        speed=e.limit.maxspeed, obstype=e.limit.obstype,
                                        direction=e.limit.direct) for e in msg.edges])
            finally:
                if child.poll() is None:
                    child.send_signal(signal.SIGINT)
                    child.wait(timeout=5)
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    Path(sys.argv[2]).write_text(json.dumps(readback(Path(sys.argv[1]))))
