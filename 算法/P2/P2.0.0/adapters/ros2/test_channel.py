"""ROS Humble on reserved localhost domain 155 only. No SDK and no vehicle."""

from contextlib import contextmanager
import math
import multiprocessing
import struct
import os
import sys
import threading
import time
import unittest
from unittest.mock import patch

from rclpy.serialization import deserialize_message, serialize_message

from ..control.controller import Controller
from ..control.frozen import t100
from ..control.test_vectors import context, pose, tick
from . import codec
from .channel import ControllerClient, ControllerServer


def serve(pipe):
    server = ControllerServer(context(), t100(), pose(10.))
    try:
        server.start()
        pipe.send(os.getpid())
        pipe.recv()
    finally:
        server.close()
        pipe.close()
    if any(k.startswith(("ld_planning_msgs", "ld_control_feedback_msgs", "c1_control",
                         "carla_sim_msgs", "sta_nav_msgs")) for k in sys.modules):
        raise AssertionError("legacy ROS modules imported")


@contextmanager
def local_pair():
    server = ControllerServer(context(), t100(), pose(10.))
    server.start()
    try:
        client = ControllerClient(context())
        try:
            if not client.wait_ready(5.):
                raise RuntimeError("local_service_not_ready")
            yield server, client
        finally:
            client.close()
    finally:
        server.close()


class ChannelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get("ROS_DOMAIN_ID") != "155" or os.environ.get("ROS_LOCALHOST_ONLY") != "1":
            raise RuntimeError("tests require local-only ROS domain 155")

    def assert_safe(self, out):
        self.assertIsNone(out["receipt"], out)
        self.assertEqual((out["throttle"], out["brake"], out["steer"]), (0., 1., 0.))

    def equivalent(self, direct, remote, frame):
        expected, actual = direct.step(frame), remote.step(frame)
        self.assertEqual({k: v for k, v in expected.items() if k != "diagnostics"},
                         {k: v for k, v in actual.items() if k != "diagnostics"})
        for k, v in expected["diagnostics"].items():
            if k != "processing_ns":
                self.assertEqual(v, actual["diagnostics"][k], k)
        return actual

    def test_separate_process_and_exit(self):
        mp = multiprocessing.get_context("spawn")
        pipe, endpoint = mp.Pipe()
        process = mp.Process(target=serve, args=(endpoint,))
        process.start()
        endpoint.close()
        client = None
        try:
            self.assertTrue(pipe.poll(10.))
            pid = pipe.recv()
            self.assertNotEqual(pid, os.getpid())
            client = ControllerClient(context())
            self.assertTrue(client.wait_ready(5.))
            ref = Controller(context(), t100(), pose(10.))
            for i in range(46):
                if i == 0:
                    frame = tick(0, count=450, speed=.4)
                elif i < 22:
                    frame = tick(i, phase="stopping", grant=2)
                elif i == 22:
                    frame = tick(i, phase="held", grant=2)
                elif i == 23:
                    frame = tick(i, grant=3, count=450)
                else:
                    frame = tick(i, phase="cancelling" if i < 45 else "cancelled", grant=4)
                out = self.equivalent(ref, client, frame)
                z = out["diagnostics"]
                self.assertEqual(z["controller_pid"], pid)
                self.assertTrue(z["service"].startswith("/p2/simulation/v3/"))
                self.assertEqual(z["wire_version"], 3)
                self.assertEqual(z["trajectory_points"], 450 if i in (0, 23) else 0)
                self.assertEqual(len(z["trajectory_columns_sha256"]), 64)
                self.assertEqual(out["receipt"]["header"]["sequence"], i+1)
            pipe.send("close")
            process.join(5.)
            self.assertEqual(process.exitcode, 0)
            self.assert_safe(client.step(tick(46), timeout_s=.1))
        finally:
            if client is not None:
                client.close()
            if process.is_alive():
                pipe.send("close")
                process.join(5.)
            pipe.close()
            if process.is_alive():
                process.terminate()
                process.join()

    def test_repeat_resets_and_single_source(self):
        for _ in range(3):
            with local_pair() as (server, client):
                with self.assertRaisesRegex(RuntimeError, "duplicate"):
                    ControllerClient(context("another"))
                with self.assertRaisesRegex(RuntimeError, "duplicate"):
                    ControllerServer(context("another"), t100(), pose(10.))
                out = client.step(tick(0))
                self.assertEqual(out["receipt"]["header"]["sequence"], 1)
                self.assertEqual(out["throttle"], .15)
                self.assertEqual(out["diagnostics"]["request_seq"], 1)
                self.assertEqual(server.owner, client.client_id)
                client.close()
                self.assert_safe(client.step(tick(1)))
                server.close()

    def test_arrival_and_unmatched_sources(self):
        with local_pair() as (_, client):
            ref = Controller(context(), t100(), pose(10.))
            for i in range(21):
                out = self.equivalent(ref, client, tick(i, hold="goal_hold", x=9.97))
                self.assertEqual(out["receipt"]["at_goal"], i == 20)
        for invalid in ("expired", "wrong_ego", "reverse", "mixed_generation", "replay"):
            with self.subTest(invalid=invalid), local_pair() as (_, client):
                ref = Controller(context(), t100(), pose(10.))
                self.equivalent(ref, client, tick(0))
                self.equivalent(ref, client, tick(1))
                f = tick(2)
                if invalid == "expired":
                    f["trajectory"]["header"].update(stamp_ms=0, expires_ms=100)
                elif invalid == "wrong_ego":
                    f["ego"]["header"]["context"]["ego"] = "Ego_002"
                elif invalid == "reverse":
                    f["trajectory"]["points"][0]["speed"] = -.1
                elif invalid == "mixed_generation":
                    f["trajectory"]["grant"] = 9
                elif invalid == "replay":
                    f["trajectory"]["header"]["sequence"] = 1
                out = self.equivalent(ref, client, f)
                self.assertFalse(out["receipt"]["accepted"])
                self.assertEqual(out["brake"], 1.)

    def test_expired_and_rogue_request(self):
        with local_pair() as (server, client):
            self.assertTrue(client.step(tick(0))["receipt"]["accepted"])
            for client_id, deadline, expected in [
                    ("another", time.monotonic_ns()+250_000_000, "controller_source_conflict"),
                    (client.client_id, 1, "expired_or_invalid_call_deadline")]:
                req = codec.encode(tick(1), client_id, 2, deadline)
                future = client.client.call_async(req)
                client.executor.spin_until_future_complete(future, timeout_sec=.5)
                self.assertTrue(future.done())
                self.assertFalse(future.result().has_receipt)
                self.assertEqual(future.result().reason, expected)
                self.assertEqual(future.result().brake, 1.)
            self.assertEqual(server.last_request, 1)
            self.assertFalse(client.step(tick(1))["receipt"]["accepted"])

    def test_late_response_cannot_resume_motion(self):
        with local_pair() as (server, client):
            allow = threading.Event()
            started = threading.Event()
            original = server.controller.step

            def slow(frame):
                started.set()
                allow.wait(timeout=1.)
                return original(frame)

            try:
                with patch.object(server.controller, "step", slow):
                    out = client.step(tick(0), timeout_s=.1)
                    self.assertTrue(started.is_set())
                    self.assert_safe(out)
                    self.assertEqual(out["reason"], "controller_timeout")
            finally:
                allow.set()
            self.assert_safe(client.step(tick(1)))

    def test_wire_profile_and_downstream_response_checks(self):
        f = tick(0, count=450)
        req = codec.encode(f, "sender", 1, time.monotonic_ns()+100_000_000)
        self.assertEqual(codec.decode(req), f)
        result = Controller(context(), t100(), pose(10.)).step(f)
        response = codec.respond(req, result)
        with self.assertRaisesRegex(ValueError, "sequence"):
            codec.read_response(req, response, context(), 1)
        response.receipt.grant = 3
        with self.assertRaisesRegex(ValueError, "authority"):
            codec.read_response(req, response, context(), 0)
        req.profile = "reverse"
        with self.assertRaisesRegex(ValueError, "profile"):
            codec.decode(req)
        req.version = 2
        with self.assertRaisesRegex(ValueError, "version"):
            codec.decode(req)

    def test_remote_or_unreserved_domain_refused(self):
        for changes in (dict(ROS_LOCALHOST_ONLY="0"), dict(ROS_DOMAIN_ID="0"),
                        dict(ROS_DISCOVERY_SERVER="unavailable")):
            with patch.dict(os.environ, changes), self.assertRaises(ValueError):
                ControllerClient(context())


    def test_columns_lossless_cdr(self):
        for count in (2, 3, 90, 450, 4096):
            frame = tick(0, count=count)
            frame["trajectory"].update(reason="避障·测试", behavior="avoid_left")
            for i, p in enumerate(frame["trajectory"]["points"]):
                p["pose"].update(x=-i-.08, y=math.sin(i)/4, yaw=-math.pi*.0002*i)
                p["speed"] = i/2048.
            req = codec.encode(frame, "test", 1, time.monotonic_ns()+100_000_000)
            received = deserialize_message(serialize_message(req), type(req))
            self.assertEqual(received, req)
            decoded = codec.decode(received)
            self.assertEqual(frame, decoded)
            for p, q in zip(frame["trajectory"]["points"], decoded["trajectory"]["points"], strict=True):
                def binary(point):
                    pose = point["pose"]
                    return struct.pack("!4d", pose["x"], pose["y"], pose["yaw"], point["speed"])
                self.assertEqual(binary(p), binary(q))  # Includes signed zero.

    def test_invalid_column_shapes_and_values(self):
        def encode(count=17):
            return codec.encode(tick(0, count=count), "test", 1, time.monotonic_ns()+100_000_000)

        for field in ("x_m", "y_m", "yaw_rad", "speed_mps"):
            req = encode()
            getattr(req.trajectory, field).pop()
            with self.assertRaisesRegex(ValueError, "columns_mismatch"):
                codec.decode(req)
            for invalid in (math.inf, math.nan):
                req = encode()
                getattr(req.trajectory, field)[1] = invalid
                with self.assertRaisesRegex(ValueError, "invalid_number"):
                    codec.decode(req)

        req = encode()
        req.has_trajectory = False
        with self.assertRaisesRegex(ValueError, "hidden_trajectory"):
            codec.decode(req)
        with self.assertRaisesRegex(ValueError, "invalid_point_array"):
            encode(4097)
        req = encode(4096)
        for field in ("x_m", "y_m", "yaw_rad", "speed_mps"):
            getattr(req.trajectory, field).append(0.)  # Bypass the generated property setter.
        with self.assertRaisesRegex(ValueError, "columns_mismatch"):
            codec.decode(req)
        for count in (0, 1):
            out = Controller(context(), t100(), pose(10.)).step(codec.decode(encode(count)))
            self.assertFalse(out["receipt"]["accepted"])
            self.assertEqual(out["brake"], 1.)

    def test_column_rejection_over_service(self):
        with local_pair() as (server, client):
            req = codec.encode(tick(0), client.client_id, 1, time.monotonic_ns()+480_000_000)
            req.trajectory.y_m.pop()
            pending = client.client.call_async(req)
            client.executor.spin_until_future_complete(pending, timeout_sec=.5)
            self.assertTrue(pending.done())
            result = pending.result()
            self.assertFalse(result.has_receipt)
            self.assertEqual((result.reason, result.brake, result.throttle),
                             ("trajectory_columns_mismatch", 1., 0.))
            self.assertEqual(server.last_request, 0)
            self.assertEqual(server.error, "trajectory_columns_mismatch")
            self.assertFalse(client.step(tick(0))["receipt"]["accepted"])

    def test_confirmation_must_match_sent_columns(self):
        with local_pair() as (_, client):
            original = codec.respond

            def altered(request, result):
                result["diagnostics"]["trajectory_columns_sha256"] = "0"*64
                return original(request, result)

            with patch.object(codec, "respond", altered):
                out = client.step(tick(0))
            self.assert_safe(out)
            self.assertEqual(out["reason"], "channel_error:controller_trajectory_evidence_mismatch")
            self.assert_safe(client.step(tick(1)))
