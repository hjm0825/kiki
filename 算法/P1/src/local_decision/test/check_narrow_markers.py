#!/usr/bin/env python3
"""Check the real node's markers on an isolated ROS domain using a bag fixture.

No planner or vehicle commands are published. Run with the ROS2 environment
sourced. Arguments: BAG.db3 NODE_EXECUTABLE CONFIG.yaml --output REPORT.json.
"""
import argparse
import json
import math
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import time

import rclpy
from rclpy.serialization import deserialize_message
from rosidl_runtime_py.utilities import get_message
from ld_local_decision_output_msgs.msg import GlobalPathMsg, LocalDecisionFrameMsg
from visualization_msgs.msg import Marker, MarkerArray


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bag", type=Path)
    parser.add_argument("node", type=Path)
    parser.add_argument("config", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--fixture-offset-seconds", type=float, default=1.2)
    args = parser.parse_args()
    # A dedicated domain also applies to the child process. Never inject test
    # inputs into the user's active planning domain.
    os.environ["ROS_DOMAIN_ID"] = "194"
    os.environ["ROS_LOCALHOST_ONLY"] = "1"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(args.bag.resolve().as_uri() + "?mode=ro", uri=True) as db:
        topics = {name: (i, typ) for i, name, typ in db.execute("select id,name,type from topics")}
        tid, typ = topics["/local_decision/local_decision_frame"]
        candidates = []
        for stamp, data in db.execute("select timestamp,data from messages where topic_id=? order by timestamp", (tid,)):
            frame = deserialize_message(data, get_message(typ))
            # A valid, nonzero late-route pose avoids incomplete startup frames.
            if frame.local_route_context.path_match_valid and frame.local_route_context.matched_s > 4.0:
                candidates.append((stamp, frame))
        assert candidates, "no suitable recorded decision input"
        target = candidates[-1][0] - int(args.fixture_offset_seconds * 1e9)
        stamp, fixture = min(candidates, key=lambda item: abs(item[0] - target))
        messages = {
            "/vehicle/state": fixture.vehicle_state,
            "/map/road_width_context": fixture.road_width_context,
            "/map/map_element_context": fixture.map_element_context,
            "/environment/context": fixture.environment_context,
            "/perception/obstacle_map": fixture.obstacle_map_context,
        }
        for name in ["/perception/obstacles", "/planning/local_planner_status"]:
            topic_id, topic_type = topics[name]
            row = db.execute("select data from messages where topic_id=? and timestamp<=? order by timestamp desc limit 1", (topic_id, stamp)).fetchone()
            if row:
                messages[name] = deserialize_message(row[0], get_message(topic_type))
    path = GlobalPathMsg()
    path.global_path_id = fixture.local_route_context.global_path_id
    path.path_valid = True
    path.global_path_points = fixture.local_route_context.local_reference_points
    path.total_length = path.global_path_points[-1].s
    path.remaining_length = path.total_length - fixture.local_route_context.matched_s
    messages["/planning/global_path"] = path
    rclpy.init(args=[])
    checker = rclpy.create_node("narrow_marker_integration_check", enable_rosout=False)
    frames, arrays = [], []
    subscriptions = [
        checker.create_subscription(LocalDecisionFrameMsg, "/local_decision/local_decision_frame", frames.append, 10),
        checker.create_subscription(MarkerArray, "/local_decision/narrow_passage_markers", arrays.append, 10),
    ]
    publishers = {name: checker.create_publisher(type(msg), name, 10) for name, msg in messages.items()}
    log_path = args.output.with_suffix(".node.log")
    process = None
    try:
        with log_path.open("w") as log:
            process = subprocess.Popen([
                str(args.node.resolve()), "--glog_dir:=" + str(args.output.parent / "marker_node_"),
                "--ros-args", "--params-file", str(args.config.resolve()),
            ], stdout=log, stderr=subprocess.STDOUT)
            deadline = time.monotonic() + 8.0
            while time.monotonic() < deadline:
                assert process.poll() is None, "node exited; see " + str(log_path)
                if all(pub.get_subscription_count() for pub in publishers.values()):
                    break
                rclpy.spin_once(checker, timeout_sec=0.05)
            assert all(pub.get_subscription_count() for pub in publishers.values()), "input subscriptions not discovered"
            for _ in range(25):
                for name, msg in messages.items():
                    publishers[name].publish(msg)
                until = time.monotonic() + 0.1
                while time.monotonic() < until:
                    rclpy.spin_once(checker, timeout_sec=0.01)
            ready = [f for f in frames if f.scene_recognition.narrow_passage_info.entry_path_ready]
            assert ready, "no confirmed ready reference from this fixture"
            checked = 0
            part_names = set()
            for array in arrays:
                assert array.markers and array.markers[0].action == Marker.DELETEALL
                for marker in array.markers:
                    if marker.action != Marker.ADD or marker.type != Marker.LINE_STRIP:
                        continue
                    assert marker.header.frame_id == "map" and marker.pose.orientation.w == 1.0
                    assert marker.scale.x > 0.0 and marker.color.a > 0.0
                    assert len(marker.points) >= 2
                    assert all(math.isfinite(v) for p in marker.points for v in [p.x, p.y, p.z])
                    part_names.add(marker.ns)
                    if marker.ns != "narrow_passage" or marker.id != 0:
                        continue
                    marker_time = marker.header.stamp.sec + marker.header.stamp.nanosec * 1e-9
                    frame = min(ready, key=lambda f: abs(f.header.timestamp - marker_time))
                    assert abs(frame.header.timestamp - marker_time) < 0.08
                    narrow = frame.scene_recognition.narrow_passage_info
                    reference = narrow.generated_centerline
                    assert len(reference) == len(marker.points)
                    for p, q in zip(reference, marker.points):
                        assert math.hypot(p.x - q.x, p.y - q.y) < 1e-7
                        assert all(math.isfinite(v) for v in [p.x, p.y, p.s, p.yaw, p.curvature])
                    for a, b in zip(reference, reference[1:]):
                        assert 0 < b.s - a.s <= 0.40001
                        assert math.hypot(b.x - a.x, b.y - a.y) > 1e-7
                    gate = min(reference, key=lambda p: abs(p.s - narrow.entry_s))
                    assert abs(gate.s - narrow.entry_s) < 1e-5
                    assert math.hypot(gate.x - narrow.entry_center_x, gate.y - narrow.entry_center_y) < 1e-5
                    yaw_error = gate.yaw - narrow.entry_center_yaw
                    assert abs(math.atan2(math.sin(yaw_error), math.cos(yaw_error))) <= 0.05
                    checked += 1
            assert checked > 0, "no actual full-reference marker received"
            assert {"narrow_entry_connection", "narrow_channel_interior", "narrow_exit_reference"} <= part_names
            # Stop all input publication; the node's input timeout must remove
            # stale lines, not leave a previously valid line visible in RViz.
            until = time.monotonic() + 0.8
            previous_count = len(arrays)
            while time.monotonic() < until:
                rclpy.spin_once(checker, timeout_sec=0.02)
            assert len(arrays) > previous_count
            assert all(m.action == Marker.DELETEALL for m in arrays[-1].markers)
            report = {"domain_id": 194, "fixture_timestamp_ns": stamp, "decision_frames": len(frames),
                      "ready_frames": len(ready), "validated_full_markers": checked,
                      "part_names": sorted(part_names), "timeout_clears_markers": True,
                      "reference_geometry_checked": True, "vehicle_execution_checked": False}
            args.output.write_text(json.dumps(report, indent=2) + "\n")
            print(json.dumps(report))
    finally:
        if process and process.poll() is None:
            process.send_signal(signal.SIGINT)
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        checker.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
