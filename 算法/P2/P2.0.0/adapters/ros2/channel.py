"""Local request/reply between the two independent S SDK processes, one run per pair."""

import hashlib
import json
import os
import socket
import threading
import time
import uuid

from rclpy.context import Context
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.qos import QoSProfile

from ..control import contract as c
from ..control.controller import Controller
from ..control.corridor import BrakeMonitor
from . import codec

MAX_CALL_NS = 500_000_000


def _domain():
    c.require(os.getenv("ROS_LOCALHOST_ONLY") == "1", "simulation_requires_localhost_only")
    domain = os.getenv("ROS_DOMAIN_ID")
    c.require(domain in ("155", "156"), "simulation_requires_reserved_domain")
    c.require(not any(os.getenv(k) for k in ("ROS_DISCOVERY_SERVER", "FASTDDS_DEFAULT_PROFILES_FILE",
                                               "FASTRTPS_DEFAULT_PROFILES_FILE", "CYCLONEDDS_URI")),
              "external_discovery_not_supported")
    return int(domain)


class _Endpoint:
    def __init__(self, context, role):
        self.context = c.context(context)
        self.domain = _domain()
        encoded = json.dumps(self.context, sort_keys=True, separators=(",", ":")).encode()
        run = "run_" + hashlib.sha256(encoded).hexdigest()[:32]
        self.path = "/p2/simulation/v3/" + run + "/control"
        self.closed = False
        self.node = self.executor = None
        self.ros = Context()
        # Linux abstract socket as a lifetime lock. No listener, traffic or files.
        # There is only one T100 in this milestone, even if a second task ID is supplied.
        self.guard = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        try:
            self.guard.bind("\0p2.s.t100." + str(self.domain) + "." + role)
        except OSError as error:
            self.guard.close()
            raise RuntimeError("duplicate_or_unavailable_" + role) from error
        try:
            self.ros.init(args=[], domain_id=self.domain, initialize_logging=False)
            self.node = Node("p2_" + role + "_" + run, context=self.ros, use_global_arguments=False,
                             enable_rosout=False, start_parameter_services=False)
            self.executor = SingleThreadedExecutor(context=self.ros)
            self.executor.add_node(self.node)
        except Exception:
            self._release()
            raise

    def _release(self):
        if self.closed:
            return
        self.closed = True
        try:
            if self.executor is not None:
                self.executor.shutdown()
            if self.node is not None:
                self.node.destroy_node()
            if self.ros.ok():
                self.ros.shutdown()
        finally:
            self.guard.close()


class ControllerServer(_Endpoint):
    """Create in the control SDK process. Start and close once per scenario reset."""

    def __init__(self, context, vehicle, goal, *, corridor=None, via=None, edited=None):
        self.controller = Controller(context, vehicle, goal, corridor=corridor, via=via, edited=edited)
        self.identity = self.controller.identity
        self.owner = None
        self.last_request = 0
        self.worker = None
        self.stopping = threading.Event()
        self.error = None
        super().__init__(context, "controller")

    def start(self):
        c.require(not self.closed and self.worker is None, "server_already_started_or_closed")
        try:
            self.service = self.node.create_service(codec.StepV3, self.path, self._serve,
                                                    qos_profile=QoSProfile(depth=1))
            self.worker = threading.Thread(target=self._run, name="p2_c1_step_v2", daemon=True)
            self.worker.start()
        except Exception:
            self._release()
            raise

    def _run(self):
        try:
            while not self.stopping.is_set():
                self.executor.spin_once(timeout_sec=0.1)
        except Exception as error:
            self.error = repr(error)
            self.controller.inhibit("server_executor_failed")

    def _serve(self, request, _response):
        try:
            c.require(not self.stopping.is_set(), "controller_closing")
            c.require(0 < request.deadline_ns - time.monotonic_ns() <= MAX_CALL_NS,
                      "expired_or_invalid_call_deadline")
            c.require(bool(request.client_id) and self.owner in (None, request.client_id),
                      "controller_source_conflict")
            c.require(request.request_seq == self.last_request + 1, "request_replayed_or_missing")
            frame = codec.decode(request)
            self.owner, self.last_request = request.client_id, request.request_seq
            result = self.controller.step(frame)
            result["diagnostics"].update(lease_receive_s=self.controller.lease_wall,
                                         lease_gap_s=self.controller.lease_gap,
                                         controller_pid=os.getpid(), ros_domain=self.domain,
                                         service=self.path, request_seq=self.last_request,
                                         **codec.wire_evidence(request))
            response = codec.respond(request, result)
            c.require(time.monotonic_ns() < request.deadline_ns, "controller_deadline_exceeded")
            return response
        except Exception as error:
            # No receipt or cached command may escape from a failed transport cycle.
            reason = str(error) if isinstance(error, ValueError) else type(error).__name__
            self.error = reason
            self.controller.inhibit(reason)
            return codec.respond(request, c.fail_safe(reason))

    def close(self):
        if self.closed:
            return
        self.stopping.set()
        if self.worker is not None:
            self.executor.wake()
            self.worker.join()
        self._release()


class ControllerClient(_Endpoint):
    """Only the simulation boundary consumes returns. Never retain prior commands."""

    def __init__(self, context, *, corridor=None):
        self.monitor = BrakeMonitor(corridor)
        super().__init__(context, "control_client")
        try:
            self.client = self.node.create_client(codec.StepV3, self.path,
                                                  qos_profile=QoSProfile(depth=1))
        except Exception:
            self._release()
            raise
        self.client_id = uuid.uuid4().hex
        self.request_seq = self.receipt_seq = 0
        self.lock = threading.Lock()
        self.failure = None

    def wait_ready(self, timeout_s=10.):
        return not self.closed and self.client.wait_for_service(timeout_sec=timeout_s)

    def _inhibit(self, reason):
        self.failure = self.failure or reason
        return c.fail_safe(self.failure)

    def step(self, frame, timeout_s=0.2):
        if not self.lock.acquire(blocking=False):
            return self._inhibit("concurrent_step_rejected")
        try:
            if self.closed or self.failure:
                return self._inhibit("channel_closed")
            start = time.monotonic_ns()
            budget = int(c.number(timeout_s) * 1e9)
            c.require(0 < budget <= MAX_CALL_NS, "invalid_channel_timeout")
            deadline = start + budget
            self.request_seq += 1
            request = codec.encode(frame, self.client_id, self.request_seq, deadline)
            if not self.client.service_is_ready():
                return self._inhibit("controller_unavailable")
            if time.monotonic_ns() >= deadline:
                return self._inhibit("request_deadline_exceeded")
            stop = self.monitor.step(frame)
            future = self.client.call_async(request)
            remaining = max(0., (deadline - time.monotonic_ns()) / 1e9)
            self.executor.spin_until_future_complete(future, timeout_sec=remaining)
            if not future.done():
                self.client.remove_pending_request(future)
                return self._inhibit("controller_timeout")
            expected=self.context
            p=frame["permission"]
            if p["context"]!=expected:
                c.require(p["context"]==dict(expected,route=expected["route"]+1,segment=1)
                          and not p["move"] and p["phase"]=="preparing" and p["reason"]=="route_rebind"
                          and frame["trajectory"] is None and frame["ego"]["speed"]==0.,
                          "route_rebind_not_stopped")
                expected=c.context(p["context"])
            result = codec.read_response(request, future.result(), expected, self.receipt_seq, stop)
            if self.failure or time.monotonic_ns() >= deadline:
                return self._inhibit("late_controller_response")
            if result["receipt"] is None:
                return self._inhibit(result["reason"])
            c.require(all(result["diagnostics"].get(k) == v
                          for k, v in codec.wire_evidence(request).items()),
                      "controller_trajectory_evidence_mismatch")
            completed = time.monotonic_ns()
            if completed >= deadline:
                return self._inhibit("late_controller_response")
            if expected!=self.context:
                c.require(result["receipt"]["accepted"] and result["receipt"]["stopped"] and
                          not result["throttle"] and result["brake"]>0,"route_rebind_unconfirmed")
                self.context=expected
            self.receipt_seq = result["receipt"]["header"]["sequence"]
            result["diagnostics"]["round_trip_ns"] = completed - start
            return result
        except Exception as error:
            reason = str(error) if isinstance(error, ValueError) else type(error).__name__
            return self._inhibit("channel_error:" + reason)
        finally:
            self.lock.release()

    def close(self):
        with self.lock:
            self._release()
