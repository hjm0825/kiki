"""Strict trajectory checks without ROS communication.

With the generated StepV3 types on PYTHONPATH, from the project root run
python -B -m unittest P2.tests.test_point_validation
python -B -m P2.tests.test_point_validation --bench
"""

import gc
from hashlib import sha256
from importlib.util import find_spec
import math
from statistics import median
import struct
import sys
from time import thread_time_ns
import unittest

from P2.adapters.control import contract as c


def payload(count=450):
    ctx = dict(ego="Ego_001", task="unit", **{key: 1 for key in c.REVISIONS})

    def header(source):
        return dict(context=ctx.copy(), source=source, instance="unit", sequence=1,
                    stamp_ms=0, expires_ms=100, version=1)

    points = [{"pose": {"x": 140. + i * .05, "y": 330. + i * 1e-11,
                        "yaw": -1.e-9 * i}, "speed": 1.5 - i * .0001}
              for i in range(count)]
    return dict(now_ms=0,
                ego=dict(header=header("vehicle"), pose=dict(x=140., y=330., yaw=0.),
                         speed=0., measured=True),
                permission=dict(context=ctx.copy(), grant=1, phase="running",
                                reason="route_activated", move=True),
                trajectory=dict(header=header("lp"), grant=1, behavior="follow",
                                reason="path", points=points))


def expected_bytes(points):
    # Independent scalar packing in the StepV3 little-endian column order.
    return [b"".join(struct.pack("<d", p["speed"] if key == "speed" else p["pose"][key])
                     for p in points) for key in ("x", "y", "yaw", "speed")]


def encoded_bytes(columns):
    output = []
    for col in columns:
        if sys.byteorder == "big":
            col = col[:]
            col.byteswap()
        output.append(col.tobytes())
    return output


class PointValidation(unittest.TestCase):
    def reject(self, frame, why):
        for check in (c.frame_shape, c.frame_columns):
            with self.assertRaisesRegex(ValueError, why):
                check(frame)

    def test_shape_and_limits_remain_independent_of_motion_checks(self):
        for count in (0, 1, 2, 450, 4096):
            frame = payload(count)
            self.assertIsNone(c.frame_shape(frame))
            values = c.frame_columns(frame)
            self.assertEqual([len(a) for a in values], [count] * 4)
            self.assertEqual(encoded_bytes(values), expected_bytes(frame["trajectory"]["points"]))
        self.reject(payload(4097), "invalid_point_array")
        frame = payload(2)
        frame["trajectory"]["points"] = tuple(frame["trajectory"]["points"])
        self.reject(frame, "invalid_point_array")

    def test_missing_extra_same_count_and_non_dictionary(self):
        for key in ("pose", "speed", "x", "y", "yaw"):
            for change in ("omit", "extra", "replace"):
                with self.subTest(field=key, change=change):
                    f = payload(3)
                    point = f["trajectory"]["points"][-1]
                    outer = key in ("pose", "speed")
                    container = point if outer else point["pose"]
                    if change != "extra":
                        del container[key]
                    if change != "omit":
                        container["alias"] = 0.
                    self.reject(f, "invalid_fields_pose" if outer else "invalid_fields_x")
        f = payload(2)
        f["trajectory"]["points"][1] = ["pose", "speed"]
        self.reject(f, "invalid_fields_pose")
        f["trajectory"]["points"][1] = dict(pose=(0., 0., 0.), speed=0.)
        self.reject(f, "invalid_fields_x")

    def test_all_numeric_columns_and_positions_reject_lossy_coercion(self):
        class PretendFloat(float):
            pass

        class PretendInt(int):
            pass

        for key in ("x", "y", "yaw", "speed"):
            for bad in (True, False, None, "0.0", PretendFloat(.1), PretendInt(1),
                        math.nan, math.inf, -math.inf):
                with self.subTest(field=key, bad=bad):
                    f = payload(3)
                    point = f["trajectory"]["points"][1]
                    target = point if key == "speed" else point["pose"]
                    target[key] = bad
                    self.reject(f, "invalid_number")
        for i in (0, 225, 449):
            f = payload()
            f["trajectory"]["points"][i]["speed"] = math.inf
            self.reject(f, "invalid_number")

    def test_no_validation_cache_for_mutable_point_or_header(self):
        f = payload()
        before = c.frame_columns(f)
        f["trajectory"]["points"][-1]["pose"]["y"] = math.nan
        self.reject(f, "invalid_number")
        self.assertTrue(math.isfinite(before[1][-1]))
        f = payload(2)
        f["ego"]["measured"] = 1
        self.reject(f, "invalid_measured_flag")
        f = payload(2)
        f["trajectory"]["header"]["sequence"] = True
        self.reject(f, "invalid_integer")


@unittest.skipUnless(find_spec("p2_control_interfaces"), "Needs the generated StepV3 types")
class RealColumns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from P2.adapters.ros2 import codec
        cls.codec = codec

    def test_baseline_digest_and_every_bit(self):
        f = payload()
        wire = self.codec.encode(f, "client", 1, 1000000000)
        evidence = self.codec.wire_evidence(wire)
        self.assertEqual(evidence, dict(wire_version=3, trajectory_layout="xy_yaw_speed_columns_f64",
                         trajectory_points=450, trajectory_columns_sha256=
                         "3871175c06f3a559d1571c35479f53e3a9f0c15b731c3aee5f11c6a267016880"))
        pts = f["trajectory"]["points"]
        special = [-0., 0., math.ulp(0.), -math.ulp(0.), math.nextafter(.1, 1.),
                   -sys.float_info.max, sys.float_info.max, 1, 2**53 - 1]
        for i, value in enumerate(special):
            pts[449-i] = dict(pose=dict(x=value, y=-value, yaw=value), speed=-value)
        expected = expected_bytes(pts)
        request = self.codec.encode(f, "client", 2, 1000000000)
        t = request.trajectory
        self.assertEqual(encoded_bytes((t.x_m, t.y_m, t.yaw_rad, t.speed_mps)), expected)
        self.assertEqual(self.codec.wire_evidence(request)["trajectory_columns_sha256"],
                         sha256(b"".join(expected)).hexdigest())
        decoded = self.codec.decode(request)
        self.assertIsNone(c.frame_shape(decoded))
        self.assertEqual(decoded, f)
        self.assertEqual(expected_bytes(decoded["trajectory"]["points"]), expected)

    def test_encoder_rejects_last_point_before_any_wire_conversion(self):
        for value in (True, math.nan, "1", None):
            f = payload()
            f["trajectory"]["points"][-1]["pose"]["yaw"] = value
            with self.assertRaisesRegex(ValueError, "invalid_number"):
                self.codec.encode(f, "client", 1, 1000000000)

    def test_decoder_refuses_bad_columns_and_hidden_trajectory(self):
        for field in ("x_m", "y_m", "yaw_rad", "speed_mps"):
            request = self.codec.encode(payload(), "client", 1, 1000000000)
            column = getattr(request.trajectory, field)
            for bad in (math.inf, -math.inf, math.nan):
                column[-1] = bad
                with self.assertRaisesRegex(ValueError, "invalid_number"):
                    self.codec.decode(request)
            column.pop()
            with self.assertRaisesRegex(ValueError, "trajectory_columns_mismatch"):
                self.codec.decode(request)
        request = self.codec.encode(payload(2), "client", 1, 1000000000)
        request.has_trajectory = False
        with self.assertRaisesRegex(ValueError, "hidden_trajectory"):
            self.codec.decode(request)

    def test_no_trajectory_and_stop_view_keep_distinct_flags(self):
        f = payload(2)
        f["permission"].update(move=False, grant=2, phase="stopping")
        f["trajectory"] = None
        req = self.codec.encode(f, "client", 1, 1000000000)
        self.assertFalse(req.has_stop_view or req.has_trajectory)
        self.assertEqual(self.codec.decode(req), f)
        f["stop_view"] = dict(header=dict(f["ego"]["header"], source="stop_monitor"), grant=2,
                              pose=f["ego"]["pose"].copy(), sample_expires_ms=500,
                              profile_sha256="a" * 64)
        req = self.codec.encode(f, "client", 2, 1000000000)
        self.assertFalse(req.has_trajectory)
        self.assertTrue(req.has_stop_view)
        self.assertEqual(self.codec.decode(req), f)
        req.has_stop_view = False
        with self.assertRaisesRegex(ValueError, "hidden_stop_view"):
            self.codec.decode(req)


def benchmark():
    """Thread CPU only. This does not measure the service or deadline."""
    from P2.adapters.ros2 import codec
    f = payload()
    wire = codec.encode(f, "client", 1, 1000000000)
    if codec.decode(wire) != f:
        raise ValueError("round trip differs")
    print(codec.wire_evidence(wire))

    def iteration():
        request = codec.encode(f, "client", 1, 1000000000)
        frame = codec.decode(request)
        c.frame_shape(frame)
        codec.wire_evidence(request)

    def pose_pass():
        for point in f["trajectory"]["points"]:
            c.pose(point["pose"])
            c.number(point["speed"])

    tests = (("shape", lambda: c.frame_shape(f)), ("encode", lambda: codec.encode(f, "client", 1, 1000000000)),
             ("decode", lambda: codec.decode(wire)), ("pose", pose_pass), ("round", iteration))
    enabled = gc.isenabled()
    try:
        gc.disable()
        for label, operation in tests:
            for _ in range(5):
                operation()
            times = []
            for _ in range(9):
                start = thread_time_ns()
                for _ in range(15):
                    operation()
                times.append((thread_time_ns() - start) / 15000.)
            print(label, round(median(times), 2), "us/450", round(min(times), 2), round(max(times), 2))
    finally:
        if enabled:
            gc.enable()


if __name__ == "__main__":
    if sys.argv[1:] == ["--bench"]:
        benchmark()
    else:
        unittest.main()
