"""Pure, in-memory Q28 counterexamples. No SDK, ROS or historical run is started."""
import copy
import json
import math
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from P2.tests.assessment import metrics


def inputs(case="M01", count=24):
    ctx = dict(ego="Ego_001", task="test")
    edge = dict(id="static", borrow_left=case == "M04", borrow_right=False)
    manifest = dict(step_ms=50, p2_context=ctx, snapshot=dict(goal_pose=[140.075, 330., 0.]),
                    condition=dict(case_id=case, graph=dict(edges=[edge])),
                    version=dict(id="P2MVP_Planning"), control=dict(id="C1MVP_Control"))
    frames, diagnostics = [], []
    for i in range(count):
        t = i*50
        moving = i < 3
        holding = i >= 3
        h = dict(context=ctx, source="c1", instance="test", stamp_ms=t,
                 expires_ms=t+100, sequence=i+1, version=1)
        receipt = dict(header=h, accepted=True, stopped=i >= 23, at_goal=i >= 23, grant=1)
        ctl = dict(receipt=receipt, throttle=.1 if moving else 0., brake=float(holding),
                   target_speed=.5 if moving else 0., state="tracking" if moving else "braking",
                   diagnostics=dict(origin="c1_simulation_adapter", tracker_executed=moving,
                                    processing_ns=100000, round_trip_ns=300000))
        decision = dict(now_ms=t, version=1, compute_us=250, roundtrip_us=440,
                        permission=dict(move=True, phase="running", grant=1, context=ctx),
                        validation=dict(ok=True), constraints=dict(stop=False, speed_limit=1.5),
                        trajectory=dict(behavior="follow" if moving else "stop",
                                        reason="route_follow" if moving else "goal_hold"))
        p2 = dict(case_id=case, context=ctx, control=ctl, decision=decision,
                  input=dict(events=[], observations=dict(complete=True, objects=[])))
        frames.append(dict(sim_ms=t, sdk_ms=t, task_start_ms=0, speed=.5 if moving else 0.,
                           x=140.+min(i, 3)*.025, y=330., yaw=0., yaw_rate=0.,
                           acceleration=0., steer_deg=0., collision=False, objects=[], clearance=None,
                           swept_road_lower_m=.6, road_margin=.7, swept_clearance_lower_m=None,
                           arrived=False, p2=p2, resources=dict(wall_ns=t*1000000,
                                                              cpu_ns=t*200000, rss_mib=50.)))
        rows = [dict(name="P2MVP_Planning", elapsedTime=i+1, ec=int(i+1 == count)),
                dict(name="Ego_001-C1MVP_Control", elapsedTime=1, ec=0)]
        packet = dict(moduleStatus=rows, ec=900 if i+1 == count else 0, stepMessage=dict(timestamp=t))
        diagnostics.append(dict(sim_ms=t, value=dict(packet=packet)))
    return frames, manifest, diagnostics


class Measurements(unittest.TestCase):
    def test_raw_values_and_original_limits(self):
        frames, manifest, diag = inputs()
        frames[-1]["arrived"] = True
        decision = frames[-1]["p2"]["decision"]
        decision.update(trajectory=None, permission=dict(decision["permission"], phase="arrived", move=False))
        frames[1]["acceleration"] = 0.5
        preserved = copy.deepcopy((frames, manifest, diag))
        output = metrics.evaluate(frames, manifest, diag)
        json.dumps(output, allow_nan=False)
        self.assertEqual(preserved, (frames, manifest, diag))
        self.assertEqual(output["rules_version"], "Q28-T100-20261221-v1")
        self.assertEqual(len(output["metrics"]), 33)
        self.assertEqual(len({r["dimension"] for r in output["metrics"].values()}), 6)
        self.assertEqual(set(output["missing_metrics"]), {"planning.timeout", "control.timeout"})
        self.assertEqual(output["failed_metrics"], ["mean_speed"])
        m = output["metrics"]
        self.assertEqual((m["jerk"]["value"], m["jerk"]["verdict"]), (10., "通过"))
        self.assertEqual(m["arrival_error"]["value"], 0.)
        self.assertEqual(m["planning.p95"]["value"], 23)
        self.assertEqual(m["planning.p99"]["value"], 24)
        self.assertEqual(m["cpu_pct"]["value"], 20.)
        self.assertEqual(m["cpu_pct"]["samples"], 23)
        self.assertEqual(m["clearance"]["verdict"], "不适用")
        self.assertEqual(output["events"]["stopped_05"], 1150)
        self.assertEqual(output["events"]["c1_stopped"], 1150)
        self.assertAlmostEqual(output["supplementary"]["c1_processing_ms"]["mean"], .1)

    def test_tolerance_never_relaxes_limit_and_float_roundoff_is_reported(self):
        rows, manifest, _ = inputs()
        rows[1]["acceleration"] = .51
        m = metrics.evaluate(rows, manifest)["metrics"]
        self.assertEqual(m["jerk"]["verdict"], "失败")  # 10.2 < limit + tolerance
        rows[1]["acceleration"] = math.nextafter(3., 4.)
        m = metrics.evaluate(rows, manifest)["metrics"]
        self.assertEqual(m["accel"]["verdict"], "通过")
        self.assertGreater(m["accel"]["value"], 3.)
        rows[1]["acceleration"] = 3.001
        self.assertEqual(metrics.evaluate(rows, manifest)["metrics"]["accel"]["verdict"], "失败")

    def test_interruption_replay_and_malformed_input(self):
        rows, manifest, _ = inputs()
        for damage in (rows[:4]+rows[5:], [*rows[:3], rows[2]], [], [None]):
            result = metrics.evaluate(damage, manifest)
            self.assertFalse(result["continuous"])
            self.assertEqual(len(result["missing_metrics"]), 33)
        rows[0]["collision"] = True
        out = metrics.evaluate(rows, dict(manifest, status="interrupted"))
        self.assertIn("collision", out["failed_metrics"])
        self.assertIn("boundary", out["missing_metrics"])
        rows[0]["p2"]["context"] = {"task": "other"}
        self.assertIn("completion", metrics.evaluate(rows, manifest)["missing_metrics"])

    def test_unconfirmed_or_corrupted_topics(self):
        rows, manifest, _ = inputs()
        rows[0]["p2"]["control"]["receipt"]["header"]["source"] = "wrong"
        rows[0]["swept_road_lower_m"] = -.001
        rows[1]["yaw_rate"] = None
        rows[2]["acceleration"] = float("nan")
        rows[3]["resources"]["wall_ns"] = rows[2]["resources"]["wall_ns"]
        result = metrics.evaluate(rows, manifest)
        json.dumps(result, allow_nan=False)
        self.assertTrue({"unauthorized", "boundary", "lat_acc", "accel", "jerk", "cpu_pct",
                         "planning.p95"} <= set(result["missing_metrics"]))
        self.assertEqual(result["events"]["response"], 50)

    def test_road_safety_is_separate_from_completion(self):
        rows, manifest, _ = inputs("M05")
        for i, f in enumerate(rows):
            f["objects"] = [dict(id=1)]
            f.update(clearance=.09, swept_clearance_lower_m=.08)
            f["collision"] = i in (5, 6, 8)
            f["road_margin"] = -.1 if i >= 9 else .01
        result = metrics.evaluate(rows, manifest)
        self.assertTrue({"clearance", "boundary", "collision"} <= set(result["failed_metrics"]))
        self.assertEqual(result["metrics"]["collision"]["frames"], [250, 400])
        self.assertEqual(result["metrics"]["boundary"]["value"], 1)
        self.assertIn("completion", result["not_applicable"])
        self.assertIn("response", result["missing_metrics"])
        rows[2]["clearance"] = None
        partial = metrics.evaluate(rows, manifest)["metrics"]["clearance"]
        self.assertEqual(partial["verdict"], "失败")
        self.assertIn("缺证", partial["reason"])
        self.assertEqual(partial["samples"], len(rows)-1)
        self.assertAlmostEqual(partial["value"], .09)

    def test_missing_clearance_never_implies_pass_or_masks_known_contact(self):
        rows, manifest, _ = inputs("M05")
        for f in rows:
            f.update(objects=[dict(id=1)], clearance=.10, swept_clearance_lower_m=.05)
        self.assertEqual(metrics.evaluate(rows, manifest)["metrics"]["clearance"]["verdict"], "通过")
        rows[2]["clearance"] = None
        self.assertIn("clearance", metrics.evaluate(rows, manifest)["missing_metrics"])
        rows[3]["clearance"] = 0.
        result = metrics.evaluate(rows[:6]+rows[7:], manifest)
        self.assertFalse(result["continuous"])
        self.assertEqual(set(result["failed_metrics"]), {"collision", "clearance"})
        self.assertEqual(result["metrics"]["clearance"]["ms"], 150)

    def test_clocks_and_coordination(self):
        rows, manifest, diag = inputs()
        last = diag[-1]["value"]["packet"]
        last.update(ec=900)
        last["moduleStatus"][0]["ec"] = 1
        last["moduleStatus"][1]["feedback"] = "shutdown"
        for sample in diag:
            sample["value"]["packet"]["moduleStatus"][0]["timeout"] = False
        diag[1]["value"]["packet"]["moduleStatus"][0]["timeout"] = True
        m = metrics.evaluate(rows, manifest, diag)["metrics"]
        self.assertEqual(m["planning.max"]["value"], 24)
        self.assertEqual(m["control.max"]["samples"], 23)
        self.assertEqual(m["control.timeout"]["verdict"], "缺证")
        self.assertEqual(m["planning.timeout"]["verdict"], "失败")
        self.assertAlmostEqual(m["planning.timeout"]["value"], 100./24)
        diag.append(diag[0])
        self.assertIn("planning.mean", metrics.evaluate(rows, manifest, diag)["missing_metrics"])

    def test_callback_zero_cannot_certify_service_performance(self):
        rows, manifest, diag = inputs()
        for d, f in zip(diag, rows):
            d["value"]["packet"]["moduleStatus"][1]["elapsedTime"] = 0
            f["p2"]["control"]["diagnostics"].update(processing_ns=6000000, round_trip_ns=11000000)
            f["p2"]["decision"].update(compute_us=20000, roundtrip_us=51000)
        report = metrics.evaluate(rows, manifest, diag)
        self.assertEqual(report["metrics"]["control.mean"]["value"], 0)
        self.assertEqual(report["metrics"]["control.mean"]["verdict"], "通过")
        self.assertIn("未计入 C1", report["metrics"]["control.mean"]["method"])
        self.assertEqual(report["supplementary"]["c1_tracker"]["calls"], 3)
        self.assertEqual(len(report["service_metrics"]), 16)
        self.assertEqual(set(report["failed_service_metrics"]), {
            "c1_processing_ms.mean", "c1_round_trip_ms.mean", "c1_round_trip_ms.p95",
            "planner_round_trip_ms.mean"})
        self.assertEqual(report["missing_service_metrics"], [])
        m = report["service_metrics"]["c1_round_trip_ms.p95"]
        self.assertEqual((m["reference"], m["value"], m["limit"]), ("control.p95", 11., 10.))

    def test_service_gaps_and_clock_domains(self):
        rows, manifest, diag = inputs("M11")
        rows[3]["p2"]["control"]["diagnostics"]["processing_ns"] = 400000  # greater than full round trip
        rows[4]["p2"]["control"]["diagnostics"]["processing_ns"] = 0
        for f in rows[-3:]:
            f["p2"]["decision"] = dict(origin="independent_guard",
                                      permission=f["p2"]["decision"]["permission"])
            f["p2"]["fault"] = dict(observed_ms=1050, observed="planner_timeout",
                                   at_ms=1050, elapsed_us=500999)
        out = metrics.evaluate(rows, manifest, diag)
        self.assertEqual(len(out["missing_service_metrics"]), 16)
        self.assertAlmostEqual(out["supplementary"]["fault_wall_ms"], 500.999)
        self.assertEqual(out["supplementary"]["planner_round_trip_ms"]["expected"], 22)
        self.assertEqual(out["supplementary"]["planner_round_trip_ms"]["samples"], 21)
        self.assertEqual(out["supplementary"]["c1_processing_ms"]["samples"], 22)
        self.assertEqual(out["supplementary"]["c1_round_trip_ms"]["samples"], 23)
        self.assertNotIn("planning.max", out["missing_metrics"])
        for key, value in (("source", "wrong"), ("sample_ms", 120), ("gaps", ["loss"])):
            corrupted = copy.deepcopy(diag)
            corrupted[2][key] = value
            self.assertIn("planning.max", metrics.evaluate(rows, manifest, corrupted)["missing_metrics"])
        diag[2]["value"]["packet"]["stepMessage"]["timestamp"] += 50
        self.assertIn("control.max", metrics.evaluate(rows, manifest, diag)["missing_metrics"])
        self.assertEqual(len(metrics.evaluate([], manifest, [])["missing_service_metrics"]), 16)

    def test_cancel_pause_and_unexpected_reactivation(self):
        rows, manifest, _ = inputs("M09")
        rows[1]["p2"]["input"]["events"] = [
            dict(command="pause", cause="A", header=dict(source="operator")),
            dict(command="pause", cause="B", header=dict(source="safety"))]
        rows[2]["p2"]["input"]["events"] = [dict(command="resume", cause="A", header=dict(source="operator"))]
        out = metrics.evaluate(rows, manifest)
        self.assertEqual(out["metrics"]["wrong_restart"]["frames"], [50])
        self.assertIn("unauthorized", out["failed_metrics"])
        self.assertIn("wrong_decision", out["failed_metrics"])

    def test_avoidance_requires_authority_and_closed_return(self):
        rows, manifest, _ = inputs("M04")
        for i in range(3):
            rows[i]["p2"]["input"]["observations"]["objects"] = [{"id": "1"}]
            rows[i]["p2"]["decision"]["trajectory"].update(behavior="avoid_left", reason="left_pass:1")
        result = metrics.evaluate(rows, manifest)
        self.assertIn("detour", result["missing_metrics"])
        rows[0].update(x=180., y=330.)
        rows[1].update(x=181., y=332.)
        rows[2].update(x=183., y=330.)
        rows[2]["p2"]["decision"]["trajectory"].update(behavior="follow", reason="route_follow")
        result = metrics.evaluate(rows, manifest)
        self.assertAlmostEqual(result["metrics"]["detour"]["value"], math.sqrt(5)+math.sqrt(8)-3.)
        self.assertEqual(result["metrics"]["switches"]["value"], 0)
        manifest["condition"]["graph"]["edges"][0]["borrow_left"] = False
        self.assertIn("unauthorized", metrics.evaluate(rows, manifest)["failed_metrics"])

    def test_physical_stop_and_c1_receipt_are_not_interchangeable(self):
        frames, manifest, _ = inputs("M06")
        for f in frames[3:]:
            f["speed"] = .03
            f["p2"]["control"]["receipt"]["stopped"] = False
        events = metrics.evaluate(frames, manifest)["events"]
        self.assertIn("stopped_05", events)
        self.assertNotIn("stopped_005", events)
        self.assertNotIn("c1_stopped", events)

    def test_rules_integrity(self):
        with mock.patch.object(metrics, "RULES_SHA", "changed"):
            with self.assertRaisesRegex(ValueError, "摘要"):
                metrics.evaluate([], {})


if __name__ == "__main__":
    unittest.main()
