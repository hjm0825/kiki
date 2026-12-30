"""Isolated synthetic Q27 wait evidence. These objects are never recorded or dispatched."""
from copy import deepcopy
import unittest

from .attempt import AFTER_STOP
from .cases import compile_case
from .efficiency import apply
from .metrics import _Report
from .scenarios import context, header, pose
from .wait_audit import partition


def sample(case):
    ctx = context("a"*32, case, "b"*64)
    params = case["condition"]["params"]
    ops = {50: ("takeover", "takeover", "automatic_authority_revoked"),
           1150: ("return_auto", "automatic", "customer_decision_required"),
           1200: ("choose", "choice", "customer_resumed")}
    rows = []
    for t in range(0, 1300, 50):
        seq = t // 50 + 1
        held = 50 <= t < 1200
        v = .1 if t < 100 else .01 if t == 1250 else 0.
        point = pose(189.999 + min(t, 100)/10000, 370., 0.)
        since = max(0, t - 100) if v == 0 else 0
        grant = 3 if held else 2 if t == 0 else 4
        phase = "held" if t == 1150 else "stopping" if held else "running"
        reason = ("pause_confirmed" if t == 1150 else "takeover_suspension" if held else
                  "route_activated" if t == 0 else "customer_resumed")
        permit = dict(phase=phase, reason=reason, grant=grant, context=ctx, move=not held)
        z = dict(lease_received=True, lease_reason="accepted", lease_enabled=not held,
                 stationary_ms=since, measurement_stamp_ms=t, measurement_sequence=seq,
                 speed_mps=v, authority_phase=phase, authority_reason=reason, trajectory_stamp_ms=t)
        if held:
            z["stop"] = (dict(mode="controlled", reason="braking", remaining_steps=1,
                              available_m=10., required_m=.1, brake=1.) if t == 50 else
                         dict(mode="held", reason="zero_speed", remaining_steps=0, brake=1.))
        receipt = dict(header=header(ctx, "c1", t, seq), accepted=True, stopped=since >= 1000, grant=grant)
        ctrl = dict(diagnostics=z, receipt=receipt, brake=1. if held else 0., steer=0., reason=phase,
                    throttle=0. if held else .1, target_speed=0. if held else .1)
        scene = dict(position_fix=dict(header=header(ctx,"localization",t,seq), pose=point, quality=True))
        prod = dict(guard=dict(valid=True, stop=False), ld=dict(valid=True, stop=False, speed_limit=1.5))
        trajectory = None if held else dict(grant=grant, behavior="follow", reason="route",
                                              header=header(ctx, "lp", t, seq))
        z.update(trajectory_sequence=seq, tracker_executed=not held, behavior="follow", trajectory_reason="route")
        d = dict(permission=permit, trajectory=trajectory, pauses=["control:manual"] if held else [],
                 validation=dict(ok=not held), product=prod, now_ms=t)
        prev = rows[-1]["p2"]["control"] if t else None
        applied = dict(source_ms=t-50, accepted=True, **{k:prev[k] for k in
                       ("brake","throttle","steer","reason")}) if prev else None
        last = prev["receipt"] if prev else None
        p = dict(context=ctx, case_id=case["case_id"], fault=None, control=ctrl, decision=d,
                 input=dict(scene=scene, now_ms=t, observations=dict(complete=True), events=[], receipt=last))
        f = dict(sim_ms=t, p2=p, control=applied, execution_receipt=last, task_start_ms=0,
                 absolute_measurement=deepcopy(scene["position_fix"]), speed=v, **point)
        if t in ops:
            action, method, accepted = ops[t]
            sender = "operator" if t == 1200 else "execution_monitor"
            name = "sample-" + action
            session = "sample-takeover"
            req = dict(id=name, source_ms=t, op="takeover", action=action, params=deepcopy(params))
            wire = dict(id=name, header=header(ctx, sender, t, seq), session=session, choice="continue", action=method)
            reply = dict(id=name, session=session, action=method, accepted=True, reason=accepted,
                         source_ms=t, relocalized=t == 1200)
            if t == 1150:
                reply["takeover"] = dict(session=session, returned=True, displaced=False)
            proof = dict(receipt=deepcopy(receipt), grant=grant, move=not held, locks=[], stopped=receipt["stopped"],
                         speed=v, pose=[point[k] for k in ("x","y","yaw")], module=deepcopy(reply))
            ack = dict(id=name, source_ms=t, op="takeover", reason=accepted, status="applied", evidence=proof)
            prod.update(operation_reply=reply, incident=dict(ack=ack))
            f.update(incident_request=req, execution_input=wire)
            scene.update(operation_request=deepcopy(wire))
        rows.append(f)
    o = dict(trigger_ms=50, response_ms=50, events={"实测停稳":1100, "交回自动":1150, "客户选择":1200},
             findings=[], arrival=True, recovery=True, recovered=True, prohibited_ms=list(range(50,1200,50)))
    manifest = dict(condition=case, step_ms=50, frame_count=len(rows), p2_context=ctx)
    r = _Report(rows, manifest, o)
    r.events["dispatch"] = 0
    r.decisions()
    for k in ("duration","mean_speed","detour"):
        r.put(k, "测试", 1.)
    return r


class ManualWait(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = compile_case(3955)

    def test_first_tick_proof_retains_unadjusted_time(self):
        r = sample(self.case)
        original = deepcopy(r.metrics["wait"])
        self.assertEqual(original["value"], 1.15)
        apply(r)
        rec = r.supplement["point_to_point_budget"]
        self.assertEqual(rec["raw"]["wait"], original)
        self.assertEqual([s["duration_ms"] for s in rec["wait_segments"]["intervals"]], [50,1000,50,50])
        self.assertEqual(rec["wait_segments"]["unknown_ms"], 0)
        self.assertEqual((r.metrics["wait"]["value"], r.metrics["wait"]["verdict"]), (0., "通过"))

    def test_automatic_braking_is_not_manual_motion(self):
        case = compile_case(3964)
        r = sample(case)
        apply(r)
        proof = r.supplement["point_to_point_budget"]["wait_segments"]
        self.assertGreater(proof["braking_path_m"], 0.)
        self.assertEqual(proof["stopped_path_m"], 0.)
        self.assertFalse(proof["manual_motion_proven"])
        self.assertEqual(r.metrics["wait"]["verdict"], "缺证")

    def test_refuse_reordered_or_missing_records(self):
        for mode in ("missing", "swap", "extra", "unknown", "delayed", "conflict", "ghost", "zero"):
            with self.subTest(mode=mode):
                r = sample(self.case)
                if mode == "missing": r.rows.pop(5)
                if mode == "swap": r.rows[2], r.rows[3] = r.rows[3], r.rows[2]
                if mode == "extra": r.rows[5]["incident_request"] = r.rows[1]["incident_request"]
                if mode == "unknown": r.wait_intervals = (None,) + r.wait_intervals[1:]
                if mode == "delayed": r.o["events"]["客户选择"] += 50
                if mode == "conflict": r.o["findings"].append(dict(kind="缺证"))
                if mode == "ghost": r.wait_intervals = (True,) + r.wait_intervals[1:]
                if mode == "zero": r.metrics["wait"]["value"] = 0.
                apply(r)
                self.assertEqual(r.metrics["wait"]["verdict"], "缺证")
                self.assertIsNone(r.supplement["point_to_point_budget"]["wait_segments"]["avoidable_ms"])

    def test_refuse_mismatched_receipts_and_stale_authority(self):
        for tick, key, value in (
            (1, "incident_request.action", "return_auto"),
            (1, "p2.control.diagnostics.stop.remaining_steps", 2),
            (1, "p2.control.diagnostics.stop.available_m", 0.),
            (2, "p2.control.diagnostics.stop.mode", "hard"),
            (1, "execution_input.header.source", "operator"),
            (1, "p2.decision.product.operation_reply.accepted", False),
            (1, "p2.decision.product.incident.ack.evidence.grant", 2),
            (5, "p2.control.receipt.header.stamp_ms", 0),
            (5, "p2.control.diagnostics.measurement_sequence", 1),
            (6, "control.throttle", .03),
            (6, "p2.decision.permission.move", True),
            (7, "p2.decision.product.guard.stop", True),
            (7, "p2.decision.product.interlocks", ["other"]),
            (7, "p2.input.observations.complete", False),
            (8, "speed", .1),
            (9, "p2.control.receipt.stopped", True),
            (22, "p2.control.diagnostics.stationary_ms", 950),
            (23, "p2.decision.product.operation_reply.session", "old"),
            (23, "p2.input.receipt", None),
            (24, "p2.input.scene.position_fix.header.stamp_ms", 1150),
            (24, "absolute_measurement.quality", False),
            (24, "p2.decision.trajectory.grant", 2),
            (24, "p2.decision.product.operation_reply.relocalized", False),
            (25, "speed", 0.),
        ):
            with self.subTest(tick=tick, key=key):
                r = sample(self.case)
                e = r.rows[tick]
                *path, leaf = key.split(".")
                for k in path:
                    e = e[k]
                e[leaf] = value
                result = partition(r, r.metrics["wait"])
                self.assertFalse(result["verified"])
                self.assertEqual(result["unknown_ms"], 1150)

    def test_does_not_convert_failure_or_unknown_to_pass(self):
        for verdict in ("缺证", "失败"):
            r = sample(self.case)
            r.metrics["wait"].update(value=11.6 if verdict=="失败" else None, verdict=verdict)
            old = deepcopy(r.metrics["wait"])
            apply(r)
            self.assertEqual(r.metrics["wait"], old)


def retry(case):
    """A unit-level command trace, no trajectory payload is resubmitted."""
    r = sample(case)
    name = case["display_id"] + "/invalid_recovery"
    ctx = r.manifest["p2_context"]
    begin, stop, end = 50, 1100, 1200
    r.o["events"] = {"实测停稳":stop, "实停后补充请求":end, "旧轨迹复用检查":end}
    for f in r.rows:
        t, p = f["sim_ms"], f["p2"]
        d, c = p["decision"], p["control"]
        perm = d["permission"]
        for k in ("incident_request", "execution_input"):
            f.pop(k, None)
        p["input"]["scene"].pop("operation_request", None)
        d["product"].pop("operation_reply", None)
        inc = d["product"]["incident"] = dict(ack=None, begin_ms=begin, source_ms=t, missing=0,
             pending=["invalid_recovery"] if begin <= t < end else [], stopped_ms=stop if t>=stop else None)
        d["event_results"] = []
        if begin <= t < end:
            d["pauses"] = ["operator:operator_request"]
            if perm["phase"] == "stopping": perm["reason"] = "stopping_for_pause"
        elif t >= end:
            perm["reason"] = "resumed"
        c["diagnostics"]["authority_reason"] = perm["reason"]
        if t in (begin, end):
            op, why = ("pause","revoked") if t == begin else ("resume","resumed")
            p["input"]["events"] = [dict(command=op, cause="operator_request",
                header=header(ctx, "operator", t, (t//50+1)*32))]
            d["event_results"] = [dict(ok=True, reason=why)]
        if t == begin:
            f["incident_request"] = dict(id=name, op="invalid_recovery", action="invalid_recovery",
                params=case["condition"]["params"], source_ms=begin)
        if t == end:
            prior = r.rows[0]["p2"]["decision"]["trajectory"]
            revoked = dict(accepted=False, expired=True, moving=True, prior_grant=2, current_grant=4,
                at_ms=end, reason="lp_sequence_not_increasing", header=deepcopy(prior["header"]))
            c["diagnostics"]["revoked_trajectory"] = revoked
            ev = dict(pause=dict(ok=True, reason="revoked"), attempt=dict(ok=True, reason="resumed"),
                pause_ms=begin, attempt_ms=end, hold_grant=3, low_ms=100,
                original={k:deepcopy(prior[k]) for k in ("header","grant","behavior")},
                current={k:deepcopy(d["trajectory"][k]) for k in ("header","grant")}, old=deepcopy(revoked))
            inc.update(state="stale_rejected_current_used", ack=dict(op="invalid_recovery",
                id=name, source_ms=end, reason="stale_rejected_current_used", status="applied", evidence=ev))
    r.decisions()
    return r


class StaleHeaderWait(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = compile_case(4003, supplement=AFTER_STOP)

    def test_evidence_scope_and_old_trajectory_header_only(self):
        r = retry(self.case)
        prev = deepcopy(r.metrics["wait"])
        apply(r)
        result = r.supplement["point_to_point_budget"]
        self.assertEqual(result["raw"]["wait"], prev)
        self.assertEqual(r.metrics["wait"]["value"], 0)
        self.assertEqual(result["wait_segments"]["stale_id"], 1)
        self.assertEqual(result["wait_segments"]["accepted_id"], 25)
        original = retry(compile_case(4003))
        self.assertFalse(partition(original, original.metrics["wait"])["verified"])

    def test_header_evidence_cannot_be_reused(self):
        for key, value in (("accepted",True), ("moving",False), ("current_grant",3), ("prior_grant",1),
                           ("reason",""), ("expired",False), ("at_ms",1150)):
            with self.subTest(key=key):
                r = retry(self.case)
                p = r.rows[24]["p2"]
                p["control"]["diagnostics"]["revoked_trajectory"][key] = value
                p["decision"]["product"]["incident"]["ack"]["evidence"]["old"][key] = value
                apply(r)
                self.assertEqual(r.metrics["wait"]["verdict"], "缺证")

    def test_unbound_command_or_refused_resume(self):
        for tick, bad in ((1, "source"), (24, "sequence"), (24, "response"), (24, "tracker")):
            with self.subTest(bad=bad):
                r = retry(self.case)
                p = r.rows[tick]["p2"]
                if bad == "source": p["input"]["events"][0]["header"]["source"] = "other"
                if bad == "sequence": p["input"]["events"][0]["header"]["sequence"] = 2
                if bad == "response": p["decision"]["event_results"][0]["ok"] = False
                if bad == "tracker": p["control"]["diagnostics"]["tracker_executed"] = False
                self.assertFalse(partition(r,r.metrics["wait"])["verified"])


def transition(ctx, zone, target, visit, x):
    """One isolated boundary for the temporal auditor, no S recording."""
    former = "outdoor" if target=="indoor" else "indoor"
    ack = 1200
    req = dict(region=zone, context=ctx, mode=target, visit=visit, direction=1, rolling=False,
               begin_ns=1150000000, deadline_ns=3150000000, request=zone+"/unit")
    rows = []
    for t in range(0, 1350, 50):
        seq = t//50 + 1
        mode = former if t < ack else target
        speed = .01 if t < 100 or t == 1300 else 0.
        pos = pose(x-.08+min(t,100)*.00001,370.,0.)
        coords = list(pos.values())
        origin = [180.,370.] if mode=="indoor" else [0.,0.]
        why = ("upstream:stop_requested," if t == ack else "") + zone+":localization"
        hold = 50 <= t <= ack
        sample = dict(mode=mode, source_ms=t, origin=origin, local_pose=[pos["x"]-origin[0],
                      pos["y"]-origin[1], 0.], map_pose=coords, simulated=True, quality=True)
        fix = dict(header=header(ctx, "localization", t, seq), mode=mode, pose=pos, quality=True)
        loc = dict(simulated=True, ms=t, moving_switch=False, measured_x=pos["x"],
                   active_before=former if t<=ack else target,
                   active_mode=mode, active_sample=sample, request=None, reply=None)
        scene = dict(position_fix=fix)
        if t == ack:
            response = dict(header=header(ctx, "localization", t, seq), request=req, acknowledged=True,
                            confirmed=True, quality=True, jump=False, actual_mode=target)
            loc.update(eligibility="verified", current=True, scheduled_ms=t, candidate=deepcopy(sample),
                       request=req, reply=response)
            scene["localization"] = deepcopy(response)
        nav = dict(mode=mode, authorized=t>=ack, confirmed=req if t>=ack else None,
                   pending=deepcopy(req) if t==1150 else None, result="waiting_for_measured_stop" if t<1150
                   else "awaiting_localization" if t<ack else "verified_switch")
        v = dict(inside=True, visit=visit, granted=t>=ack, zone=zone, request=req["request"],
                 stop_id=zone+"_stop", accepted_instance=ctx["task"] if t>=ack else "",
                 accepted_sequence=seq if t>=ack else 0)
        ld = dict(valid=True, stop=t==ack, speed_limit=0. if t==ack else 1.5, visits=[v], reason=why)
        prod = dict(guard=dict(valid=True,stop=False), ld=ld, localization=nav)
        perm = dict(context=ctx, phase="running", move=True, grant=2, reason="route_activated")
        tr = dict(header=header(ctx,"lp",t,seq), grant=2, behavior="stop" if hold else "follow",
                  reason=why if t<=ack else "route", points=[dict(speed=0. if hold else .1)])
        d = dict(now_ms=t, pauses=[], product=prod, permission=perm, validation=dict(ok=True), trajectory=tr)
        z = dict(lease_received=True, lease_enabled=True, lease_reason="accepted", measurement_stamp_ms=t,
                 measurement_sequence=seq, authority_phase="running", authority_reason=perm["reason"], speed_mps=speed,
                 stationary_ms=max(0,t-100) if not speed else 0, trajectory_stamp_ms=t, trajectory_sequence=seq,
                 behavior=tr["behavior"], trajectory_reason=tr["reason"], tracker_executed=not hold)
        receipt = dict(header=header(ctx,"c1",t,seq), grant=2, accepted=True, stopped=1100<=t<=1250)
        ctrl = dict(receipt=receipt, diagnostics=z, throttle=0. if hold else .05, brake=1. if hold else 0.,
                    target_speed=0. if hold else .1, steer=0., reason=tr["reason"])
        prior = rows[-1]["p2"]["control"] if t else None
        actual = dict(accepted=True, source_ms=t-50,
                      **{k:prior[k] for k in ("steer","brake","throttle","reason")}) if t else None
        last = prior["receipt"] if t else None
        p = dict(fault=None, context=ctx, control=ctrl, decision=d, input=dict(scene=scene, receipt=last,
                 now_ms=t, observations=dict(complete=True), events=[]))
        rows.append(dict(sim_ms=t, speed=speed, execution_receipt=last, control=actual, p2=p, localization=loc, **pos))
    return rows


class LocalizationWait(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = context("a"*32, compile_case(3823), "b"*64)

    def test_stop_before_each_switch_and_immediate_release(self):
        from .wait_audit import _boundary
        for args in (("q27_enter","indoor",1,180.), ("q27_exit","outdoor",2,210.)):
            rows = transition(self.ctx, *args)
            parts = _boundary(rows,self.ctx,1200,args[0],args[1],args[3])
            self.assertEqual([b-a for _,a,b in parts],[50,1000,50,50,50])

    def test_switch_refuses_missing_stops_and_reordered_replies(self):
        from .wait_audit import _boundary
        for tick, key, value in ((2, "speed",.1), (3, "control.throttle",.1),
            (22, "p2.control.receipt.stopped",False), (23, "p2.decision.product.localization.pending.visit",9),
            (24, "localization.reply.quality",False), (24, "localization.active_before","indoor"),
            (24, "localization.candidate.local_pose",[]), (24, "localization.scheduled_ms",1000),
            (24, "p2.decision.trajectory.reason","unrelated"), (24, "p2.control.diagnostics.tracker_executed",True),
            (25, "p2.input.receipt",None), (26,"speed",0.)):
            with self.subTest(key=key):
                rows = transition(self.ctx,"q27_enter","indoor",1,180.)
                item = rows[tick]
                *keys, leaf = key.split(".")
                for name in keys:
                    item = item[name]
                item[leaf] = value
                with self.assertRaises(ValueError):
                    _boundary(rows,self.ctx,1200,"q27_enter","indoor",180.)
