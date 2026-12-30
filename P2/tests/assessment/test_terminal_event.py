"""In-memory tests. No recording, runtime, planner or comparator dependency."""

from copy import deepcopy
from hashlib import sha256
import struct
import unittest

if __package__:
    from .terminal_event import refine_m04
else:
    from terminal_event import refine_m04


def fixture():
    task = "ab" * 16
    ctx = dict(ego="Ego_001", task=task, epoch=2, stage=1, map=4, scene=5,
               vehicle=9, route=1, segment=1, composition=6)
    pose = dict(x=219.92, y=330., yaw=0.)
    status = dict(mode="hard", reason="stop_unauthorized", required_m=None,
                  remaining_steps=0, available_m=None, brake=1.)
    # Use a different end time, task and lease origin from any recorded run.
    events = [dict(sim_ms=0, object_id=1, action="scene", params=dict(at_ms=0,
                   command=dict(op="add", id=1, x=180., y=330., yaw=0., length=2., width=2., height=1.))),
              dict(sim_ms=80000, object_id=0, action="stop_mode",
                   params=dict(**status, grant=2, reason_code="goal_stopped"))]
    frames = []
    for ms, final, phase, cause in ((79950, False, "running", "route_activated"),
                                     (80000, True, "arrived", "goal_stopped")):
        seq, grant = ms//50+1, 2 if final else 1

        def header(source):
            return dict(context=ctx.copy(), source=source, instance=task, sequence=seq, stamp_ms=ms,
                        expires_ms=ms+100, version=1)

        reason = "arrived" if final else "goal_hold"
        applied = dict(source_ms=ms-50, accepted=True, throttle=0., brake=1., steer=0., reason="goal_hold")
        permission = dict(context=ctx.copy(), phase=phase, reason=cause, move=not final, grant=grant)
        ego = dict(header=header("vehicle"), measured=True, speed=0., pose=pose.copy())
        previous = deepcopy(frames[0]["p2"]["control"]["receipt"]) if final else None
        packet = dict(now_ms=ms, version=1, op="step", events=[], ego=ego, receipt=previous)
        mission = dict(active=not final, completed=int(final), pending=0,
                       reason="goal_stopped" if final else "dispatched")
        decision = dict(now_ms=ms, version=1, permission=permission, settled=final, pauses=[],
                        mission=mission, trajectory=None, event_results=[], validation=dict(ok=not final))
        receipt = dict(header=header("c1"), accepted=True, stopped=True, at_goal=not final, grant=grant)
        diag = dict(origin="c1_simulation_adapter", wire_version=3, tracker_executed=False,
                    lease_received=True, lease_enabled=not final, lease_closed=final, lease_reason="accepted",
                    lease_receive_s=32.05 if final else 32., lease_gap_s=32.05-32. if final else .05,
                    speed_mps=0., measurement_sequence=seq, measurement_stamp_ms=ms, request_seq=seq,
                    authority_phase=phase, authority_reason=cause, position_reached=True, fault="",
                    controller=dict(version="C1.0.0", frozen=True), stationary_ms=1050 if final else 1000)
        ctrl = dict(state="braking" if final else "arrived", receipt=receipt, reason=reason,
                    diagnostics=diag, throttle=0., brake=1., steer=0., target_speed=0., cte=None)
        if final:
            diag.update(stop=status.copy(), trajectory_points=0, trajectory_columns_sha256=sha256().hexdigest())
            coordinates = []
        else:
            pts = [dict(pose=dict(pose, x=x), speed=0.) for x in (219.92, 220.02)]
            decision["trajectory"] = dict(header=header("lp"), behavior="stop", grant=1,
                                          reason="goal_hold", points=pts)
            coordinates = [[219.92, 330.], [220.02, 330.]]
            wire = struct.pack("<8d", 219.92, 220.02, 330., 330., 0., 0., 0., 0.)
            diag.update(trajectory_points=2, trajectory_sequence=seq, trajectory_stamp_ms=ms,
                        trajectory_reason="goal_hold", behavior="stop",
                        trajectory_columns_sha256=sha256(wire).hexdigest())
        p = dict(decision=decision, input=packet, control=ctrl, case_id="M04", context=ctx.copy(),
                 origin="S/TAD Sim SDK + T100 simulation", fault=None, protection="", stop_view=None)
        frames.append(dict(**pose, sim_ms=ms, sdk_ms=ms, task_start_ms=0, speed=0., acceleration=0.,
                           yaw_rate=0., steer_deg=0., jerk=0., arrived=final, failed="", collision=False,
                           traffic_changes=[], tracker_reason=reason, plan_valid=not final,
                           plan_status="missing" if final else "valid", plan_ms=None if final else ms,
                           plan_speed=None if final else 0., target_speed=None if final else 0.,
                           trajectory=coordinates, control=applied, p2=p,
                           navigation=dict(task=task, commands=[], phase=phase)))
    return events, *frames, dict(status="arrived", reason="goal_stopped", collision=False,
                                arrived=True, measured_stop=True)


class TerminalEvent(unittest.TestCase):
    def reject(self, *edits):
        args = fixture()
        for path, value in edits:
            obj = args
            *keys, field = path.split(".")
            for key in keys:
                obj = obj[int(key) if key.isdigit() else key]
            if value is Ellipsis:
                del obj[field]
            else:
                obj[field] = value
        with self.subTest(edits=edits), self.assertRaises(ValueError):
            refine_m04(*args)

    def test_keeps_original_events_and_all_inputs(self):
        args = fixture()
        before = deepcopy(args)
        a, b = refine_m04(*args)
        self.assertIs(a, args[0][0])
        self.assertIs(b, args[0][1])
        self.assertEqual(args, before)

    def test_incomplete_extra_reordered_or_unrelated_event(self):
        events, *tail = fixture()
        for invalid in ([], events[:1], events[::-1], events+[events[1]], None):
            with self.assertRaises(ValueError):
                refine_m04(invalid, *tail)
        for change in (("0.0.params.command.width", 6.), ("0.0.object_id", True),
                       ("0.0.params.command.op", "edit"), ("0.1.params.new_key", "ignore"),
                       ("0.1.sim_ms", 79950), ("0.1.action", "resume"), ("0.1.object_id", False),
                       ("0.1.params.brake", True), ("0.1.params.grant", 3), ("2.p2.case_id", "M05")):
            self.reject(change)
        self.reject(("0.1.params.mode", "held"), ("2.p2.control.diagnostics.stop.mode", "held"))

    def test_continuity_and_arrival(self):
        for change in (("1.sim_ms", 79900), ("2.sdk_ms", 80000.), ("1.speed", .000001),
                       ("2.speed", False), ("2.acceleration", float("nan")), ("2.collision", 0),
                       ("2.failed", ...), ("1.x", 219.91), ("2.arrived", 1), ("3.measured_stop", False),
                       ("2.p2.decision.settled", False), ("2.p2.decision.mission.completed", 0),
                       ("1.p2.control.diagnostics.stationary_ms", 950), ("2.p2.input.ego.measured", False),
                       ("2.p2.control.diagnostics.position_reached", False)):
            self.reject(change)
        self.reject(("1.x", 218.), ("2.x", 218.), ("1.p2.input.ego.pose.x", 218.),
                    ("2.p2.input.ego.pose.x", 218.))

    def test_identity_lease_and_feedback(self):
        for change in (("1.p2.decision.permission.grant", True), ("2.p2.decision.permission.move", True),
                       ("1.p2.control.receipt.at_goal", False), ("2.p2.control.receipt.at_goal", True),
                       ("2.p2.control.receipt.accepted", False), ("2.p2.control.receipt.header.stamp_ms", 79950),
                       ("2.p2.input.receipt.grant", 2), ("2.p2.input.receipt.header.context.task", "wrong"),
                       ("2.p2.control.diagnostics.lease_closed", False), ("2.p2.control.diagnostics.lease_gap_s", .1),
                       ("1.p2.control.diagnostics.lease_gap_s", .5), ("2.p2.control.receipt.grant", 1),
                       ("2.p2.context.scene", False), ("2.p2.control.diagnostics.controller.frozen", False)):
            self.reject(change)

    def test_trajectory_and_control(self):
        for change in (("1.p2.decision.trajectory.points.1.speed", 1e-10),
                       ("1.p2.control.diagnostics.trajectory_columns_sha256", "forged"),
                       ("1.p2.control.reason", "tracking"), ("1.p2.control.brake", .99),
                       ("2.p2.decision.trajectory", {}), ("2.trajectory", [[1., 2.]]),
                       ("2.p2.control.diagnostics.tracker_executed", True),
                       ("2.p2.control.diagnostics.trajectory_sequence", 1), ("2.control.source_ms", 79900),
                       ("2.control.throttle", .01), ("2.control.brake", True), ("2.control.accepted", False),
                       ("2.p2.control.steer", .01), ("2.p2.control.diagnostics.stop", ...)):
            self.reject(change)


if __name__ == "__main__":
    unittest.main()
