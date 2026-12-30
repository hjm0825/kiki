"""Wire 3 audit counterexamples. Entirely in memory, no planner or controller."""

from copy import deepcopy
from hashlib import sha256
import json
import math
import unittest

from P2.tests.assessment.stop_audit import StopAudit


def digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False).encode()).hexdigest()


VEHICLE = dict(front=1.767999939322527, rear=.8194394243254929, left=.7184267307520659,
               right=.7085545819025463, wheelbase=1.1989967077011539, steer_limit_rad=math.radians(25.),
               max_speed=3., brake_mps2=3.)
A, B = (dict(x=x, y=330., yaw=0.) for x in (140., 220.))
GRAPH = dict(nodes=[dict(id="A", pose=A), dict(id="B", pose=B)],
             edges=[dict(id="static", **{"from": "A"}, to="B", center=[A, B], left=4.5, right=1.5,
                         speed_limit=1.5, closed=False, borrow_left=True, borrow_right=False)])
SENSOR = dict(mode="ideal", x_m=0., y_m=0., yaw_deg=0., front_m=25., rear_m=5., left_m=10.,
              right_m=10., fov_deg=360., blind_m=0., occlusion=True, hz=20, seed=1, noise_m=0.,
              delay_ms=0, miss_rate=0., false_rate=0., ttl_ms=500,
              grid=dict(resolution=.05, width=600, height=400, origin_x=-5., origin_y=-10.))
PROFILE = digest(dict(graph=GRAPH, sensor=SENSOR, vehicle=VEHICLE))
CASE = dict(graph=GRAPH, sensor=SENSOR, objects=[], step_ms=50, case_id="M10")
CTX = dict(task="t", vehicle=int(digest(VEHICLE)[:13], 16), scene=int(digest(CASE)[:13], 16))


def series():
    """Two accelerating ticks, coast, then a known two-impulse stop and hold."""
    frames = []
    v, x, a = 0., 145., 0.
    for i in range(7):
        t = i * 50
        def header(source):
            return dict(source=source, context=CTX.copy(), sequence=i+1, version=1,
                        stamp_ms=t, expires_ms=t+100, instance="t")
        if i:
            prior = frames[-1]["p2"]["control"]
            applied = dict(source_ms=t - 50, accepted=True, brake=prior["brake"], steer=0.,
                           throttle=prior["throttle"])
            before = v
            if i < 3:
                v += .0225
            elif i == 3:
                v -= .0075
            else:
                v = max(0., v - 3. * applied["brake"] * .05)
            x += (before + v) * .025
            old, a = a, (v - before) / .05
            jerk = (a - old) * 1000. / 50
        else:
            applied, jerk = {}, None
        pose = dict(x=x, y=330., yaw=0.)
        move = i < 3
        phase, grant = ("running", 1) if move else ("fault", 2)
        reason = "route_activated" if move else "perception_invalid_or_expired"
        perm = dict(context=CTX.copy(), move=move, phase=phase, grant=grant, reason=reason)
        receipt = dict(accepted=True, stopped=False, at_goal=False, header=header("c1"), grant=grant)
        z = dict(lease_received=True, lease_enabled=move, tracker_executed=move,
                 authority_phase=phase, authority_reason=reason)
        view, brake = None, 0.
        if not move:
            view = dict(grant=grant, profile_sha256=PROFILE, pose=pose.copy(), header=header("stop_monitor"),
                        sample_expires_ms=t+500)
            if i == 3:
                brake, distance = .125, .001875
            elif i == 4:
                brake, distance = math.nextafter(v / .05 / 3., 1.), .00046875
            else:
                brake, distance = 1., 0.
            z["stop"] = dict(brake=brake, required_m=distance, remaining_steps=max(5-i, 0),
                             reason="braking" if v else "zero_speed",
                             mode="controlled" if v else "held", available_m=25.-VEHICLE["front"]-.12)
        ctrl = dict(diagnostics=z, receipt=receipt, brake=brake, throttle=.15 if i < 2 else 0.,
                    steer=0., target_speed=1. if move else 0., reason=phase, cte=None,
                    state="tracking" if move else "braking")
        ego = dict(measured=True, speed=v, pose=pose.copy(), header=header("vehicle"))
        p = dict(control=ctrl, stop_view=view, context=CTX.copy(),
                 input=dict(ego=ego, observations=dict(header=dict(stamp_ms=0))),
                 decision=dict(permission=perm, trajectory={} if move else None))
        obs = dict(mode="ideal", seed=1, source="S", state="empty", override=None,
                   delivered_ms=t, sample_ms=t, expires_ms=t+500, objects=[], pose=pose.copy(),
                   discarded=[], transitions=[], sample_event=None,
                   capture=dict(ms=t, due_ms=t, expires_ms=t+500, missed=[], ids=[],
                                false_ids=[], offsets_m={}))
        frames.append(dict(p2=p, sim_ms=t, x=x, y=330., yaw=0., speed=v, acceleration=a, jerk=jerk,
                           control=applied, observation=obs, trajectory=[], plan_valid=move,
                           plan_ms=t if move else None, plan_status="valid" if move else "missing",
                           target_speed=None, native_messages=dict(TRAFFIC=""), objects=[],
                           traffic_changes=[], collision=False, clearance=None,
                           swept_clearance_lower_m=None, road_margin=.79, swept_road_lower_m=.7))
    return frames


def hard(frame):
    ctrl = frame["p2"]["control"]
    ctrl["brake"] = 1.
    ctrl["diagnostics"]["stop"] = dict(brake=1., mode="hard", remaining_steps=0,
                                        required_m=None, available_m=None, reason="stop_unauthorized")
    frame["p2"]["stop_view"] = None


class AuditStop(unittest.TestCase):
    def verify(self, frames, case=CASE, vehicle=VEHICLE):
        audit = StopAudit(case, vehicle, CTX)
        for frame in frames:
            self.assertIsNone(audit.verify(frame))

    def reject(self, i, field, value):
        with self.subTest(index=i, field=field, value=value):
            frames = series()
            obj = frames[i]
            *path, name = field.split(".")
            for k in path:
                obj = obj[k]
            obj[name] = value
            with self.assertRaises(ValueError):
                self.verify(frames[:i+1])

    def test_valid_despite_expired_planner_observations(self):
        self.verify(series())

    def test_revocation_authority_source_and_time(self):
        for field, value in (("p2.decision.permission.grant", 1), ("p2.decision.permission.move", True),
                             ("p2.decision.trajectory", {}), ("trajectory", [[1., 1.]]),
                             ("p2.control.diagnostics.tracker_executed", True),
                             ("p2.control.diagnostics.lease_enabled", True),
                             ("p2.control.receipt.grant", 1), ("p2.control.receipt.accepted", False),
                             ("p2.control.throttle", 1.e-30), ("p2.control.steer", -.01),
                             ("p2.stop_view.header.stamp_ms", 100), ("p2.stop_view.grant", 3),
                             ("p2.stop_view.profile_sha256", "corrupt"), ("p2.stop_view.pose.yaw", .01),
                             ("p2.stop_view.header.context.task", "wrong"), ("sim_ms", 200),
                             ("p2.input.ego.measured", False), ("p2.control.target_speed", .01)):
            self.reject(3, field, value)
        self.reject(2, "p2.stop_view", {})
        self.reject(4, "p2.decision.permission.reason", "planner_exit")

    def test_independent_sensor_and_domain(self):
        for field, value in (("observation.source", "planner"), ("observation.sample_ms", 150),
                             ("observation.capture.missed", [9]), ("observation.capture.ids", [9]),
                             ("observation.capture.due_ms", 250), ("observation.override", {}),
                             ("observation.objects", [{}]), ("observation.pose.x", 144.),
                             ("traffic_changes", [{}]), ("objects", [{}]), ("collision", True),
                             ("native_messages.TRAFFIC", "bad!"), ("swept_road_lower_m", .1),
                             ("p2.stop_view", None), ("p2.control.diagnostics.stop.available_m", 99.)):
            self.reject(4, field, value)
        for change in (dict(sensor=dict(SENSOR, hz=10)), dict(graph={}), dict(objects=[{}])):
            with self.assertRaises(ValueError):
                self.verify(series(), dict(CASE, **change))
        with self.assertRaises(ValueError):
            self.verify(series(), vehicle=dict(VEHICLE, front=.01))
        for key, value in (("y", 330.12), ("yaw", .000002), ("x", 140.), ("x", 219.)):
            frames = series()
            f = frames[3]
            for target in (f, f["p2"]["input"]["ego"]["pose"], f["p2"]["stop_view"]["pose"],
                           f["observation"]["pose"]):
                target[key] = value
            with self.assertRaises(ValueError):
                self.verify(frames[:4])

    def test_forged_pose_and_changed_cause_despite_consistent_diagnostics(self):
        frames = series()
        f = frames[4]
        for target in (f, f["p2"]["input"]["ego"]["pose"], f["p2"]["stop_view"]["pose"],
                       f["observation"]["pose"]):
            target["x"] += .0001
        with self.assertRaisesRegex(ValueError, "扫掠"):
            self.verify(frames[:5])
        frames = series()
        p = frames[4]["p2"]
        p["decision"]["permission"]["reason"] = "planner_timeout"
        p["control"]["diagnostics"]["authority_reason"] = "planner_timeout"
        with self.assertRaisesRegex(ValueError, "停因"):
            self.verify(frames[:5])

    def test_script_rejection_even_with_updated_context(self):
        for changes in (dict(speed=-1.), dict(speed=3.01), dict(length=2.1),
                        dict(width=0.), dict(op="edit"), dict(y=335.49)):
            obj = dict(op="add", speed=1., length=.6, width=.6, y=336.)
            obj.update(changes)
            case = dict(CASE, objects=[dict(at_ms=2000, command=obj)])
            ctx = dict(CTX, scene=int(digest(case)[:13], 16))
            with self.assertRaises(ValueError):
                StopAudit(case, VEHICLE, ctx)._domain()

    def test_weak_or_delayed_brake_and_failed_response(self):
        for forged in (1.e-25, .12, .5, 0., True):
            frames = series()
            output = frames[3]["p2"]["control"]
            output["brake"] = output["diagnostics"]["stop"]["brake"] = forged
            with self.assertRaises(ValueError):
                self.verify(frames[:4])
        self.reject(3, "p2.control.diagnostics.stop.required_m", .00001)
        self.reject(3, "p2.control.diagnostics.stop.remaining_steps", 19)
        self.reject(4, "control.brake", .124)
        self.reject(4, "control.source_ms", 100)
        self.reject(4, "speed", .0375)
        self.reject(4, "acceleration", 0.)
        self.reject(5, "jerk", 10.01)
        self.reject(6, "jerk", 0.)
        self.reject(6, "speed", 1e-20)

    def test_early_hard_stop_latches_even_if_view_returns(self):
        frames = series()
        hard(frames[3])
        self.verify(frames[:4])
        f = frames[4]
        f["control"]["brake"] = 1.
        f["speed"] = 0.
        f["acceleration"] = -frames[3]["speed"] / .05
        f["jerk"] = (f["acceleration"] - frames[3]["acceleration"]) * 1000. / 50
        with self.assertRaisesRegex(ValueError, "锁定"):
            self.verify(frames[:5])
        hard(f)
        self.verify(frames[:5])

    def test_lost_view_forces_full_brake_before_hold(self):
        frames = series()
        hard(frames[4])
        self.verify(frames[:5])
        frame = frames[5]
        frame["control"]["brake"] = 1.
        with self.assertRaises(ValueError):
            self.verify(frames[:6])
        hard(frame)
        self.verify(frames[:6])


if __name__ == "__main__":
    unittest.main()
