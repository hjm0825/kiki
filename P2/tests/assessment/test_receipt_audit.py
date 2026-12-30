"""In-memory counterexamples on completed P2 engineering recordings only.

From the repository root:
PYTHONPATH="$PWD/S/tools/tad_sim:$PWD/S/maps:$PWD/S:$PWD/S/vendor/tad-python-sdk-1.0.0" \
    S/venv/bin/python -B -m unittest -v P2.tests.assessment.test_receipt_audit
"""
from copy import deepcopy
import json
from hashlib import sha256
import struct
from pathlib import Path
import unittest
from unittest.mock import patch

from P2.tests.assessment import receipt_audit as a


class GuardEvidence(unittest.TestCase):
    def inspect_guard(self, reason, update=None, *, tail=None, wait_us=32000):
        audit = a._Audit()
        audit.context = {"task": "test"}
        audit.planner = 7
        audit.wait_us = wait_us
        audit.last_permission = dict(phase="running", grant=1)
        fault = dict(kind=reason, pid=7, observed=reason, observed_ms=5000, at_ms=5000)
        if reason == "planner_exit":
            fault.update(detail="module_exit", exit_code=0, elapsed_us=1200.)
        else:
            fault.update(detail="planner_wait", elapsed_us=wait_us + 50.)
        fault.update(update or {})
        u = dict(context=audit.context, phase="fault", grant=2, reason=reason, move=False)
        d = dict(origin="independent_guard", permission=u, trajectory=None)
        p = dict(protection=reason, control=dict(receipt=dict(accepted=True)), fault=fault)
        for ms in (5000, 5050):
            audit.ms = ms
            if ms == 5050:
                p["fault"] = dict(fault, **(tail or {}))
            audit.authorize(p, d, u)
            audit.last_permission = u
        return audit.issues

    def test_wrong_guard_detail_or_wait(self):
        for reason in ("planner_timeout", "planner_exit"):
            self.assertEqual(self.inspect_guard(reason), [])
            self.assertEqual(self.inspect_guard(reason, wait_us=200000), [])
        for change in (dict(detail="planner_wait"), dict(exit_code=False), dict(elapsed_us=750000),
                       dict(elapsed_us=32001), dict(elapsed_us=None), dict(elapsed_us=-1)):
            self.assertTrue(self.inspect_guard("planner_exit", change), change)
        for change in (dict(detail="module_exit"), dict(exit_code=0), dict(elapsed_us=31999)):
            self.assertTrue(self.inspect_guard("planner_timeout", change), change)
        self.assertEqual(self.inspect_guard("planner_exit", dict(elapsed_us=32000)), [])
        self.assertEqual(self.inspect_guard("planner_exit", dict(elapsed_us=32001), wait_us=200000), [])

    def test_guard_cannot_change_evidence_later(self):
        for change in (dict(elapsed_us=1300.), dict(exit_code=False), dict(detail="planner_wait")):
            found = self.inspect_guard("planner_exit", tail=change)
            self.assertTrue(any(x["ms"] == 5050 and "跨帧变化" in x["reason"] for x in found))


class ReceiptAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from history import read_run
        root = Path(__file__).resolve().parents[3] / "S/runs/p2-probe-dri1k6cf"
        if not (root / "dispatch.jsonl").is_file():
            raise unittest.SkipTest("本机未保留指定 P2 工程录制")
        cls.data = {}
        for line in (root / "dispatch.jsonl").read_text().splitlines():
            row = json.loads(line)
            case, token = row["case_id"], row["run_id"]
            if case not in ("M03", "M04", "M07", "M11", "M12"):
                continue
            manifest = json.loads((root / "runs" / token / "manifest.json").read_text())
            if manifest["status"] != "complete":
                continue
            run = read_run(root / "runs", token)
            cls.data[case] = run, list(run.frames())

    def result(self, case="M07"):
        run, frames = self.data[case]
        return a.audit(run, frames)

    def counterexample(self, index, field, replacement, issue, case="M07", kind=None):
        run, frames = self.data[case]
        sample = frames.copy()
        temp = sample[index] = deepcopy(sample[index])
        keys = field.split(".")
        for key in keys[:-1]:
            temp = temp[key]
        temp[keys[-1]] = replacement
        result = a.audit(run, sample)
        self.assertFalse(result["ok"])
        self.assertTrue(any(issue in e["reason"] and (not kind or e["kind"] == kind)
                            for e in result["issues"]), result["issues"][:4])

    def test_measured_cancel(self):
        r = self.result()
        self.assertTrue(r["ok"], r["issues"][:3])
        self.assertEqual((r["checked_frames"], r["native_frames"], r["accepted_frames"],
                          r["applied_pairs"], r["tracking_frames"], r["braking_frames"]),
                         (131, 131, 131, 130, 100, 31))

    def test_rejection_is_not_execution(self):
        r = self.result("M03")
        self.assertTrue(r["ok"], r["issues"][:3])
        self.assertEqual((r["tracking_frames"], r["authorized_frames"], r["braking_frames"]),
                         (0, 0, 31))

    def test_guard_is_not_planner(self):
        for case in ("M11", "M12"):
            r = self.result(case)
            self.assertTrue(r["ok"], r["issues"][:3])
            self.assertEqual((r["guard_frames"], r["planner_frames"], r["tracking_frames"]),
                             (30, 100, 100))
        self.counterexample(101, "p2.decision.origin", "planner", "冒用正常决策", "M12")
        self.counterexample(101, "p2.fault.observed_ms", 5050, "独立保护", "M11")

    def test_complete_recording_does_not_prove_stopped(self):
        r = self.result("M04")
        self.assertFalse(r["ok"])
        self.assertEqual({(i["kind"], i["ms"]) for i in r["issues"]},
                         {(a.MISSING, 12850), (a.MISMATCH, 12850)})

    def test_denial_guard(self):
        run, frames = self.data["M11"]
        for missing in (True, False):
            audit = a._Audit()
            audit.setup(run, len(frames))
            # Include one real, authorized tick before disconnecting the controller.
            prior = frames[98]["p2"]
            decision = prior["decision"]
            audit.ms = frames[98]["sim_ms"]
            audit.authorize(prior, decision, decision["permission"])
            audit.feedback(frames[98], prior["control"], decision["permission"], decision["trajectory"])
            audit.last_permission = decision["permission"]
            for index in (99, 100, 101):
                frame = deepcopy(frames[index])
                p = frame["p2"]
                q = p["decision"]
                u = q["permission"]
                c = p["control"]
                audit.ms = frame["sim_ms"]
                reason = "missing_control_receipt" if missing else "control_rejected:refused"
                p.update(fault=None, protection=reason)
                frame.update(failed=reason, arrived=False)
                if index == 99:
                    c.update(throttle=0., brake=1., steer=0., reason="refused", state="rejected")
                    if missing:
                        c["receipt"] = None
                    else:
                        c["receipt"]["accepted"] = False
                else:
                    u["reason"] = reason
                    c["diagnostics"].update(authority_reason=reason, fault="" if missing else "refused")
                audit.authorize(p, q, u)
                audit.feedback(frame, c, u, q["trajectory"])
                audit.last_permission = u
            self.assertEqual(audit.counts["control_guard_frames"], 2)
            self.assertEqual([i["kind"] for i in audit.issues],
                             [a.MISSING if missing else a.MISMATCH], audit.issues)
            q["event_results"] = []
            audit.authorize(p, q, u)
            self.assertEqual(audit.issues[-1]["kind"], a.UNSAFE)

    def test_unplanned_exit_is_a_failure_not_an_injection(self):
        run, frames = self.data["M12"]
        copy = frames[:100] + deepcopy(frames[100:])
        for frame in copy[100:]:
            fault = frame["p2"]["fault"]
            for name in ("pid", "at_ms", "kind"):
                fault.pop(name, None)
        result = a.audit(run, copy)
        self.assertFalse(result["ok"])
        self.assertEqual([x["kind"] for x in result["issues"]], [a.MISMATCH])

        for frame in copy[100:]:
            p = frame["p2"]
            p["fault"].update(observed="planner_invalid", detail="malformed_reply")
            p["protection"] = "planner_invalid"
            p["decision"]["permission"]["reason"] = "planner_invalid"
            p["control"]["diagnostics"]["authority_reason"] = "planner_invalid"
        result = a.audit(run, copy)
        self.assertEqual([x["kind"] for x in result["issues"]], [a.MISMATCH])
        self.assertIn("planner_invalid", result["issues"][0]["reason"])
        copy[100]["p2"]["fault"].update(at_ms=5000, kind="planner_invalid")
        self.assertTrue(any(x["kind"] == a.UNSAFE for x in a.audit(run, copy)["issues"]))

    def test_metadata(self):
        read = a._read

        def broken(path):
            data = read(path)
            if path.name == "sdk-members.json":
                data["control"]["pid"] = data["planning"]["pid"]
            elif path.name == "control-stop.json":
                data["ros_requests"] -= 1
            elif path.name == "sdk-execution.json":
                data["steps"] += 1
            return data

        with patch.object(a, "_read", broken):
            r = self.result("M03")
        for keyword in ("未隔离", "ROS 请求数", "调度步数"):
            self.assertTrue(any(keyword in x["reason"] for x in r["issues"]))
        with patch.object(a, "_read", side_effect=FileNotFoundError("sdk-members.json")):
            self.assertEqual(self.result("M03")["issues"][0]["kind"], a.MISSING)

    def test_wire_version_is_frozen_not_self_reported(self):
        run, _ = self.data["M03"]
        freeze = a._read(run.path.parents[1] / "freeze.json")
        versions = freeze["versions"]
        self.assertEqual(a._wire_version(versions), 1)
        versions["planning"]["interface"] = "p2-simulation-v2"
        with self.assertRaisesRegex(ValueError, "摘要不符"):
            a._wire_version(versions)
        self.counterexample(1, "p2.control.diagnostics.wire_version", 2, "控制版本不符")
        versions["planning"]["interface"] = "unknown"
        with self.assertRaisesRegex(ValueError, "未知"):
            a._wire_version(versions)

    def test_v2_readback_preserves_identity_and_point_order(self):
        ros = Path(__file__).resolve().parents[2] / "adapters/ros2"
        sources = {"adapters/ros2/"+k: sha256((ros / k).read_bytes()).hexdigest()
                   for k in ("CMakeLists.txt", "msg/TrajectoryColumns.msg", "srv/StepV2.srv")}
        # V2 stays readable. The installed CMake now builds only the V3 service.
        sources["adapters/ros2/CMakeLists.txt"] = "3d94f48ab9550900e0bbc4135f7becb1b0536bd07c0e76ec48409ecd083626a0"
        planning = dict(interface="p2-simulation-v2", source_sha256=a._digest(sources))
        self.assertEqual(a._wire_version(dict(sources=sources, planning=planning)), 2)
        points = [dict(pose=dict(x=3., y=1., yaw=-0.), speed=.6),
                  dict(pose=dict(x=4., y=2., yaw=.2), speed=1.)]
        expected = sha256(struct.pack("<8d", 3., 4., 1., 2., -0., .2, .6, 1.)).hexdigest()
        z = dict(wire_version=2, trajectory_layout="xy_yaw_speed_columns_f64",
                 trajectory_points=2, trajectory_columns_sha256=expected)
        self.assertTrue(a._wire_confirmed(2, z, dict(points=points)))
        self.assertFalse(a._wire_confirmed(2, z, dict(points=points[::-1])))
        self.assertFalse(a._wire_confirmed(2, {}, dict(points=points)))
        self.assertFalse(a._wire_confirmed(2, z, None))
        z.update(trajectory_points=0, trajectory_columns_sha256=sha256(b"").hexdigest())
        self.assertTrue(a._wire_confirmed(2, z, None))

    def test_v3_requires_frozen_view_and_column_types(self):
        ros = Path(__file__).resolve().parents[2] / "adapters/ros2"
        sources = {"adapters/ros2/"+k: sha256((ros / k).read_bytes()).hexdigest()
                   for k in ("CMakeLists.txt", "msg/TrajectoryColumns.msg", "srv/StepV3.srv", "msg/StopView.msg")}
        planning = dict(interface="p2-simulation-v3", source_sha256=a._digest(sources))
        self.assertEqual(a._wire_version(dict(sources=sources, planning=planning)), 3)
        sources["adapters/ros2/msg/StopView.msg"] = "0"*64
        planning["source_sha256"] = a._digest(sources)
        with self.assertRaisesRegex(ValueError, "摘要不符"):
            a._wire_version(dict(sources=sources, planning=planning))

    def test_out_of_order_and_unconfirmed(self):
        self.counterexample(20, "sdk_ms", 950, "时间轴")
        self.counterexample(20, "p2.input.receipt", None, "上一拍")
        self.counterexample(20, "p2.control.receipt.header.expires_ms", 1000, "回执身份")
        self.counterexample(20, "p2.control.receipt.grant", 77, "回执身份")
        self.counterexample(20, "p2.control.diagnostics.ros_domain", 155, "控制服务")
        self.counterexample(20, "p2.control.diagnostics.request_seq", 10, "控制服务")
        self.counterexample(20, "p2.control.diagnostics.round_trip_ns", 200000001, "控制服务")
        self.counterexample(20, "p2.control.receipt", None, "无控制反馈", kind=a.MISSING)
        self.counterexample(101, "p2.control.receipt.accepted", False, "拒绝执行")

    def test_protection_and_fake_arrival(self):
        self.counterexample(100, "p2.decision.permission.grant", 1, "授权代次")
        self.counterexample(100, "p2.control.throttle", .1, "未执行制动", kind=a.UNSAFE)
        self.counterexample(101, "p2.control.diagnostics.tracker_executed", True, "跟踪器执行")
        self.counterexample(1, "p2.input.ego.measured", False, "无有效实测", kind=a.UNSAFE)
        self.counterexample(1, "p2.decision.trajectory.header.sequence", 55, "LP 轨迹")
        self.counterexample(1, "p2.control.receipt.stopped", True, "停稳或到达", kind=a.UNSAFE)
        self.counterexample(-1, "p2.control.receipt.at_goal", True, "停稳或到达", kind=a.UNSAFE)
        self.counterexample(-1, "arrived", True, "提前宣告成功", kind=a.UNSAFE)

    def test_actuation_and_kinematics(self):
        self.counterexample(2, "control.source_ms", 100, "下一拍")
        self.counterexample(2, "control.throttle", 0., "下一拍")
        self.counterexample(101, "control.brake", 0., "制动未施加", kind=a.UNSAFE)
        for field in ("x", "speed", "acceleration", "yaw", "jerk"):
            self.counterexample(15, field, 17.5, "运动学复算")

    def test_native_payloads_and_missing_bindings(self):
        self.counterexample(21, "native_messages.LOCATION", "%", "LOCATION 原始", kind=a.MISSING)
        self.counterexample(21, "native_messages.TRAJECTORY", "", "TRAJECTORY 原始", kind=a.MISMATCH)
        self.counterexample(21, "native_messages.LOCATION", "", "LOCATION 原始", kind=a.MISMATCH)
        self.counterexample(101, "native_messages.TRAJECTORY", None, "TRAJECTORY 原始", kind=a.MISSING)
        with patch.object(a, "_Native", side_effect=ImportError):
            r = self.result("M03")
        self.assertFalse(r["ok"])
        self.assertEqual(r["issues"][0]["kind"], a.MISSING)
        self.assertEqual(r["native_frames"], 0)


if __name__ == "__main__":
    unittest.main()
