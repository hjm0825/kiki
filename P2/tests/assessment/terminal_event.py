"""Separate precisely one M04 terminal diagnostic from the original scene input.

The caller verifies the frozen policy, run, audit, receipt history and pairing.
Only the scene-input check may use the returned physical event alone. Preserve
the full original event list and both complete trajectories for evidence.
"""

from hashlib import sha256
import math
import re
import struct


def _require(ok, reason):
    if not ok:
        raise ValueError("M04 终态证据不符 · " + reason)


def _same(a, b):
    # JSON equality must not accept true for 1, 0 for false or float timestamps.
    if type(a) is not type(b):
        return False
    if type(b) is dict:
        return a.keys() == b.keys() and all(_same(a[k], v) for k, v in b.items())
    if type(b) is list:
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return a == b


def _fields(obj, **expected):
    _require(type(obj) is dict, "记录类型")
    for k, v in expected.items():
        _require(k in obj and _same(obj[k], v), k)


def _header(ctx, source, ms):
    return dict(context=ctx, source=source, instance=ctx["task"], stamp_ms=ms,
                sequence=ms//50+1, expires_ms=ms+100, version=1)


def _frame(frame, ctx, ms, grant, pose, terminal):
    phase, cause, command = (("arrived", "goal_stopped", "arrived") if terminal else
                             ("running", "route_activated", "goal_hold"))
    _fields(frame, sim_ms=ms, sdk_ms=ms, task_start_ms=0, speed=0., acceleration=0.,
            yaw_rate=0., steer_deg=0., jerk=0., arrived=terminal, failed="", collision=False,
            traffic_changes=[], tracker_reason=command, plan_valid=not terminal,
            plan_status="missing" if terminal else "valid", plan_ms=None if terminal else ms,
            plan_speed=None if terminal else 0., target_speed=None if terminal else 0., **pose)
    _fields(frame["navigation"], task=ctx["task"], commands=[], phase=phase)
    _fields(frame["control"], accepted=True, source_ms=ms-50, reason="goal_hold",
            brake=1., throttle=0., steer=0.)
    p = frame["p2"]
    _fields(p, context=ctx, case_id="M04", fault=None, protection="", stop_view=None,
            origin="S/TAD Sim SDK + T100 simulation")
    _fields(p["input"], version=1, op="step", now_ms=ms, events=[])
    _fields(p["input"]["ego"], header=_header(ctx, "vehicle", ms), pose=pose, speed=0., measured=True)
    d, c = p["decision"], p["control"]
    _fields(d, version=1, now_ms=ms, settled=terminal, event_results=[], pauses=[])
    _require("origin" not in d, "独立保护不得冒充规划回执")
    _fields(d["permission"], context=ctx, grant=grant, phase=phase, reason=cause, move=not terminal)
    _fields(d["mission"], active=not terminal, completed=int(terminal), pending=0,
            reason="goal_stopped" if terminal else "dispatched")
    _fields(c, reason=command, state="braking" if terminal else "arrived",
            throttle=0., brake=1., steer=0., target_speed=0., cte=None)
    _fields(c["receipt"], header=_header(ctx, "c1", ms), accepted=True, grant=grant,
            stopped=True, at_goal=not terminal)
    z = c["diagnostics"]
    _fields(z, origin="c1_simulation_adapter", wire_version=3, tracker_executed=False,
            lease_received=True, lease_enabled=not terminal, lease_closed=terminal,
            lease_reason="accepted", authority_phase=phase, authority_reason=cause, fault="",
            measurement_sequence=ms//50+1, measurement_stamp_ms=ms, request_seq=ms//50+1,
            speed_mps=0., position_reached=True)
    _fields(z["controller"], version="C1.0.0", frozen=True)
    _require(type(z["stationary_ms"]) is int and z["stationary_ms"] >= 1000
             and z["stationary_ms"] % 50 == 0 and z["stationary_ms"] <= ms, "连续停稳")
    _require(type(z["lease_receive_s"]) is float and math.isfinite(z["lease_receive_s"])
             and type(z["lease_gap_s"]) is float and 0. < z["lease_gap_s"] < .5, "租约实收")
    if terminal:
        _fields(d, trajectory=None)
        _fields(frame, trajectory=[])
        _fields(z, trajectory_points=0, trajectory_columns_sha256=sha256().hexdigest())
        _require(not any(k in z for k in ("trajectory_sequence", "trajectory_stamp_ms",
                                         "behavior", "trajectory_reason")), "撤权后残留轨迹")
    else:
        tr = d["trajectory"]
        _fields(tr, header=_header(ctx, "lp", ms), grant=grant, behavior="stop", reason="goal_hold")
        _fields(d["validation"], ok=True)
        pts = tr["points"]
        _require(type(pts) is list and 2 <= len(pts) <= 4096 and "stop" not in z, "到位前轨迹")
        for pt in pts:
            _fields(pt, speed=0.)
            _require(all(type(pt["pose"][k]) is float and math.isfinite(pt["pose"][k])
                         for k in ("x", "y", "yaw")), "停车点")
        wire = sha256()
        for key in ("x", "y", "yaw", "speed"):
            wire.update(b"".join(struct.pack("<d", pt["speed"] if key == "speed" else pt["pose"][key])
                                 for pt in pts))
        _fields(frame, trajectory=[[pt["pose"]["x"], pt["pose"]["y"]] for pt in pts])
        _fields(z, trajectory_points=len(pts), trajectory_columns_sha256=wire.hexdigest(),
                trajectory_sequence=ms//50+1, trajectory_stamp_ms=ms, behavior="stop",
                trajectory_reason="goal_hold")
    return z


def refine_m04(events, previous, last, outcome):
    """Return the two original objects in recorded order. Invalid evidence raises ValueError."""
    try:
        _require(type(events) is list and len(events) == 2, "事件数量或类型")
        physical, diagnostic = events
        cmd = dict(op="add", id=1, x=180., y=330., yaw=0., length=2., width=2., height=1.)
        _require(_same(physical, dict(sim_ms=0, object_id=1, action="scene",
                                     params=dict(at_ms=0, command=cmd))), "初始物理事件")
        _require(_same(outcome, dict(status="arrived", reason="goal_stopped", collision=False,
                                     arrived=True, measured_stop=True)), "运行终态")
        t = last["sim_ms"]
        _require(type(t) is int and t >= 1050 and t % 50 == 0, "末帧时钟")
        ctx = previous["p2"]["context"]
        _fields(ctx, ego="Ego_001")
        _require(re.fullmatch("[0-9a-f]{32}", ctx["task"]) and all(
            type(ctx[k]) is int and ctx[k] > 0 for k in
            ("epoch", "stage", "map", "scene", "vehicle", "route", "segment", "composition")), "任务身份")
        pose = {k:last[k] for k in ("x", "y", "yaw")}
        _require(all(type(v) is float and math.isfinite(v) for v in pose.values())
                 and math.hypot(pose["x"]-220., pose["y"]-330.) <= .12
                 and abs(math.remainder(pose["yaw"], math.tau)) <= math.radians(8.), "实测到位")
        grant = previous["p2"]["decision"]["permission"]["grant"]
        _require(type(grant) is int and 0 < grant < (1 << 64)-1, "授权代次")
        old = _frame(previous, ctx, t-50, grant, pose, False)
        new = _frame(last, ctx, t, grant+1, pose, True)
        _fields(last["p2"]["input"], receipt=previous["p2"]["control"]["receipt"])
        _fields(new, controller=old["controller"], stationary_ms=old["stationary_ms"]+50,
                lease_gap_s=new["lease_receive_s"]-old["lease_receive_s"])
        status = dict(mode="hard", reason="stop_unauthorized", required_m=None, remaining_steps=0,
                      available_m=None, brake=1.)
        _fields(new, stop=status)
        expected = dict(sim_ms=t, object_id=0, action="stop_mode",
                        params=dict(**status, grant=grant+1, reason_code="goal_stopped"))
        _require(_same(diagnostic, expected), "末帧诊断")
        return physical, diagnostic
    except (KeyError, AttributeError, IndexError, TypeError, ArithmeticError, RecursionError) as exc:
        raise ValueError("M04 终态字段缺失或无效 · " + str(exc)) from exc
