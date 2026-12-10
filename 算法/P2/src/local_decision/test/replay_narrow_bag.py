#!/usr/bin/env python3
"""Replay recorded decision inputs through replay_narrow_frames without ROS I/O."""
import argparse
import bisect
from pathlib import Path
import sqlite3
import struct
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("bag", type=Path)
parser.add_argument("executable", type=Path)
parser.add_argument("--output", required=True, type=Path)
parser.add_argument("--reconstruct-inputs", action="store_true",
                    help="Rebuild omitted frame inputs from recorded input topics at the decision timestamp")
args = parser.parse_args()
with sqlite3.connect(args.bag.resolve().as_uri() + "?mode=ro", uri=True) as db:
    topics = dict(db.execute("select name,id from topics"))
    frames = topics["/local_decision/local_decision_frame"]
    obstacles = topics["/perception/obstacles"]
    snapshots = {}
    if args.reconstruct_inputs:
        from rclpy.serialization import deserialize_message, serialize_message
        from rosidl_runtime_py.utilities import get_message
        input_fields = {
            "/vehicle/state": "vehicle_state",
            "/map/road_width_context": "road_width_context",
            "/map/map_element_context": "map_element_context",
            "/perception/obstacle_map": "obstacle_map_context",
            "/planning/global_path": "global_path",
        }
        types = dict(db.execute("select id,type from topics"))
        frame_type = get_message(types[frames])
        for name, field in input_fields.items():
            topic = topics[name]
            message_type = get_message(types[topic])
            rows = list(db.execute("select timestamp,data from messages where topic_id=? order by timestamp,id", (topic,)))
            snapshots[field] = ([row[0] for row in rows], rows, message_type)

        def reconstruct(data):
            frame = deserialize_message(data, frame_type)
            # Fully populated older recordings already contain exact inputs.
            if frame.local_route_context.local_reference_points:
                return data
            stamp = int(frame.header.timestamp * 1e9)
            selected = {}
            for field, (times, rows, message_type) in snapshots.items():
                index = bisect.bisect_right(times, stamp) - 1
                if index < 0:
                    return data  # Input was not available at this decision tick.
                selected[field] = deserialize_message(rows[index][1], message_type)
            for field in input_fields.values():
                if field != "global_path":
                    setattr(frame, field, selected[field])
            path = selected["global_path"]
            vehicle = frame.vehicle_state
            if not path.path_valid or not path.global_path_points:
                return serialize_message(frame)
            nearest = min(path.global_path_points,
                          key=lambda p: (p.x-vehicle.x)**2 + (p.y-vehicle.y)**2)
            route = frame.local_route_context
            route.global_path_id = path.global_path_id
            route.matched_s = nearest.s
            route.path_match_valid = True
            route.on_global_path = True
            route.look_forward_distance = 20.0
            route.look_backward_distance = 3.0
            route.local_reference_points = [p for p in path.global_path_points
                                            if nearest.s-3.0 <= p.s <= nearest.s+20.0]
            return serialize_message(frame)
    with tempfile.NamedTemporaryFile() as stream:
        for stamp, topic, data in db.execute(
            "select timestamp,topic_id,data from messages where topic_id in (?,?) order by timestamp,id",
            (frames, obstacles),
        ):
            if args.reconstruct_inputs and topic == frames:
                data = reconstruct(data)
            stream.write(struct.pack("=IQI", 39 if topic == frames else 27, stamp, len(data)))
            stream.write(data)
        stream.flush()
        with args.output.open("w") as output:
            subprocess.run([str(args.executable.resolve()), stream.name], stdout=output, check=True)
