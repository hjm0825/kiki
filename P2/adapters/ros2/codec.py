"""Lossless mapping between the v1 business values and the StepV3 ROS 2 service."""

import hashlib
import json
import math
import sys
from p2_control_interfaces.msg import (
    RunContext, BusinessHeader, Pose, Ego, TrajectoryColumns, Permission, Receipt, StopView,
)
from p2_control_interfaces.srv import StepV3

from ..control import contract as c


def _context(value):
    converted = value.copy()
    converted["map_rev"] = converted.pop("map")
    return RunContext(**converted)


def _header(value):
    converted = value.copy()
    converted["context"] = _context(value["context"])
    converted["seq"] = converted.pop("sequence")
    return BusinessHeader(**converted)


def _pose(value):
    return Pose(x=float(value["x"]), y=float(value["y"]), yaw=float(value["yaw"]))


def encode(frame, client_id, request_seq, deadline_ns):
    columns = c.frame_columns(frame)
    ego, permission, trajectory = (frame[k] for k in ("ego", "permission", "trajectory"))
    request = StepV3.Request(
        version=c.VERSION, profile=c.PROFILE, client_id=client_id, request_seq=request_seq,
        deadline_ns=deadline_ns, now_ms=frame["now_ms"],
        ego=Ego(header=_header(ego["header"]), pose=_pose(ego["pose"]),
                speed=float(ego["speed"]), measured=ego["measured"]),
        permission=Permission(**dict(permission, context=_context(permission["context"]))),
        has_trajectory=trajectory is not None)
    if trajectory is not None:
        xs, ys, yaws, speeds = columns
        request.trajectory = TrajectoryColumns(
            header=_header(trajectory["header"]), grant=trajectory["grant"],
            behavior=trajectory["behavior"], reason=trajectory["reason"],
            x_m=xs, y_m=ys, yaw_rad=yaws, speed_mps=speeds)
    if frame.get("stop_view") is not None:
        view = frame["stop_view"]
        request.has_stop_view = True
        request.stop_view = StopView(**dict(view, header=_header(view["header"]), pose=_pose(view["pose"])))
    return request


def _read_context(msg):
    return dict(ego=msg.ego, task=msg.task, epoch=msg.epoch, stage=msg.stage,
                map=msg.map_rev, scene=msg.scene, vehicle=msg.vehicle,
                route=msg.route, segment=msg.segment, composition=msg.composition)


def _read_header(msg):
    return dict(context=_read_context(msg.context), source=msg.source, instance=msg.instance,
                sequence=msg.seq, stamp_ms=msg.stamp_ms, expires_ms=msg.expires_ms,
                version=msg.version)


def _read_pose(p):
    return dict(x=p.x, y=p.y, yaw=p.yaw)


def wire_evidence(request):
    """Hash four float64 columns in documented order, least significant byte first."""
    t = request.trajectory
    digest = hashlib.sha256()
    for col in (t.x_m, t.y_m, t.yaw_rad, t.speed_mps):
        if sys.byteorder == "big":
            col = col[:]
            col.byteswap()
        digest.update(col)
    return dict(wire_version=3, trajectory_layout="xy_yaw_speed_columns_f64",
                trajectory_points=len(t.x_m), trajectory_columns_sha256=digest.hexdigest())


def decode(request):
    c.require(request.version == c.VERSION, "wire_version_mismatch")
    c.require(request.profile == c.PROFILE, "wire_profile_mismatch")
    ego, perm, traj = request.ego, request.permission, request.trajectory
    trajectory = None
    if request.has_trajectory:
        cols = traj.x_m, traj.y_m, traj.yaw_rad, traj.speed_mps
        c.require(len(traj.x_m) <= 4096 and all(len(v) == len(traj.x_m) for v in cols),
                  "trajectory_columns_mismatch")
        c.require(all(all(map(math.isfinite, col)) for col in cols), "invalid_number")
        trajectory = dict(header=_read_header(traj.header), grant=traj.grant,
                          behavior=traj.behavior, reason=traj.reason,
                          points=[{"pose": {"x": x, "y": y, "yaw": yaw}, "speed": v}
                                  for x, y, yaw, v in zip(*cols, strict=True)])
    else:
        c.require(traj == TrajectoryColumns(), "hidden_trajectory")
    frame = dict(now_ms=request.now_ms,
                ego=dict(header=_read_header(ego.header), pose=_read_pose(ego.pose),
                         speed=ego.speed, measured=ego.measured),
                permission=dict(context=_read_context(perm.context), grant=perm.grant,
                                phase=perm.phase, move=perm.move, reason=perm.reason),
                trajectory=trajectory)
    view = request.stop_view
    if request.has_stop_view:
        frame["stop_view"] = dict(header=_read_header(view.header), grant=view.grant,
                                  pose=_read_pose(view.pose), sample_expires_ms=view.sample_expires_ms,
                                  profile_sha256=view.profile_sha256)
    else:
        c.require(view == StopView(), "hidden_stop_view")
    # Controller.step validates every decoded field before consuming it.
    return frame


def respond(request, result):
    receipt, cte = result["receipt"], result["cte"]
    response = StepV3.Response(
        version=c.VERSION, client_id=request.client_id, request_seq=request.request_seq,
        has_receipt=receipt is not None, throttle=result["throttle"], brake=result["brake"],
        steer=result["steer"], target_speed=result["target_speed"],
        has_cte=cte is not None, cte=cte if cte is not None else 0.,
        state=result["state"], reason=result["reason"],
        diagnostics_json=json.dumps(result["diagnostics"], allow_nan=False, ensure_ascii=False,
                                    separators=(",", ":")))
    if receipt is not None:
        response.receipt = Receipt(**dict(receipt, header=_header(receipt["header"])))
    return response


def read_response(request, response, context, previous_receipt_seq, expected_stop=None):
    c.require(response.version == c.VERSION and request.request_seq == response.request_seq
              and request.client_id == response.client_id, "response_identity_mismatch")
    if not response.has_receipt:
        return c.fail_safe(response.reason or "missing_c1_receipt")
    receipt = response.receipt
    h = _read_header(receipt.header)
    c.check_header(h, context, "c1", request.now_ms, previous_receipt_seq)
    c.require(receipt.grant == request.permission.grant, "response_authority_mismatch")
    c.require(0 <= response.throttle <= 1 and 0 <= response.brake <= 1
              and not (response.throttle and response.brake) and -1 <= response.steer <= 1
              and 0 <= response.target_speed <= 3, "invalid_control_values")
    c.require(response.state in ("tracking", "braking", "arrived", "rejected")
              and receipt.accepted == (response.state != "rejected"), "invalid_control_state")
    c.require(receipt.at_goal == (response.state == "arrived")
              and (not receipt.at_goal or (receipt.stopped and request.permission.move
                   and request.has_trajectory and request.trajectory.behavior == "stop"
                   and request.trajectory.reason == "goal_hold")), "invalid_arrival_receipt")
    if response.state == "tracking":
        c.require(request.permission.move and request.permission.phase == "running"
                  and request.has_trajectory and request.trajectory.behavior in
                  ("follow", "avoid_left", "avoid_right") and response.has_cte
                  and 0 <= response.cte <= 0.5, "motion_without_authority")
    else:
        # Independently calculated by the receiver from typed observations.
        # A JSON diagnostic cannot authorize a reduced brake value.
        admissible = bool(expected_stop and expected_stop["mode"] == "controlled"
                          and request.has_stop_view and receipt.accepted
                          and response.state == "braking" and not request.permission.move
                          and not request.has_trajectory and not response.has_cte
                          and response.brake == expected_stop["brake"] and response.brake > 0.)
        c.require(response.throttle == response.target_speed == 0 and
                  (response.brake == 1 or admissible and response.steer == 0),
                  "invalid_brake_response")
    return dict(receipt=dict(header=h, grant=receipt.grant, accepted=receipt.accepted,
                             stopped=receipt.stopped, at_goal=receipt.at_goal),
                throttle=response.throttle, brake=response.brake, steer=response.steer,
                target_speed=response.target_speed, cte=response.cte if response.has_cte else None,
                state=response.state, reason=response.reason,
                diagnostics=json.loads(response.diagnostics_json))
