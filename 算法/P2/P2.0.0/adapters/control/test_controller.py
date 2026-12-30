"""Run from the project root with python -B -m unittest adapters.control.test_controller."""

import math
from pathlib import Path
import subprocess
import sys
import unittest

from .controller import Controller
from .frozen import t100
from .test_vectors import context, pose, tick


def create(clock=lambda: 0.):
    return Controller(context(), t100(), pose(10.), clock=clock)


class ControlTests(unittest.TestCase):
    def test_revisit_requires_current_ordered_waypoint(self):
        ctrl=Controller(context(),t100(),pose(10.),clock=lambda:0.,via=pose(20.))
        crossing=ctrl.step(tick(0,x=10.12))
        self.assertTrue(crossing['receipt']['accepted'])
        self.assertEqual(crossing['diagnostics']['active_destination'],'via')
        self.assertFalse(crossing['diagnostics']['position_reached'])
        self.assertFalse(crossing['receipt']['at_goal'])
        before=ctrl.step(tick(1,x=10.,hold='goal_hold'))
        self.assertFalse(before['receipt']['accepted'])
        self.assertEqual(before['reason'],'goal_outside_tolerance')
        ctrl=Controller(context(),t100(),pose(10.),clock=lambda:0.,via=pose(20.))
        matched=ctrl.step(tick(0,x=20.))
        self.assertEqual(matched['diagnostics']['waypoint_passed_ms'],0)
        over=ctrl.step(tick(1,x=10.12))
        self.assertFalse(over['receipt']['accepted'])
        self.assertEqual(over['reason'],'destination_overshoot')
        ctrl=Controller(context(),t100(),pose(10.),clock=lambda:0.,via=pose(20.,yaw=math.pi))
        wrong=ctrl.step(tick(0,x=20.))
        self.assertIsNone(wrong['diagnostics']['waypoint_passed_ms'])

    def assert_brake(self, out, *, accepted):
        self.assertEqual((out["throttle"], out["brake"], out["steer"]), (0., 1., 0.))
        if accepted is None:
            self.assertIsNone(out["receipt"])
        else:
            self.assertIs(out["receipt"]["accepted"], accepted, out)
            self.assertFalse(out["receipt"]["at_goal"])

    def test_installed_tracker_config_and_first_frame(self):
        ctrl = create()
        self.assertTrue(ctrl.identity["frozen"])
        self.assertEqual(ctrl.identity["version"], "C1.0.0")
        self.assertEqual(ctrl.tracker.config.lookahead_base, .5)
        self.assertEqual(ctrl.tracker.config.throttle_limit, .15)
        out = ctrl.step(tick(0))
        self.assertEqual(out["throttle"], .15)
        self.assertEqual(out["receipt"]["header"]["stamp_ms"], 0)
        self.assertEqual(out["receipt"]["header"]["sequence"], 1)
        self.assertTrue(out["diagnostics"]["lease_enabled"])
        self.assertTrue(out["diagnostics"]["tracker_executed"])
        self.assertFalse(out["receipt"]["stopped"])
        # Run in a fresh interpreter even when ROS test modules were imported by discovery.
        subprocess.run([sys.executable, "-B", "-c",
                        "import sys; from adapters.control.controller import Controller; "
                        "assert not any(k.startswith(('rclpy', 'ld_planning_msgs', 'c1_control')) "
                        "for k in sys.modules)"], check=True, cwd=Path(__file__).resolve().parents[2])

    def test_one_tick_motion_is_not_authority_for_a_second_tick(self):
        ctrl=create()
        short=tick(0)
        short['trajectory']['header']['expires_ms']=50
        self.assertTrue(ctrl.step(short)['receipt']['accepted'])
        new=tick(1)
        new['trajectory']=short['trajectory']
        self.assert_brake(ctrl.step(new),accepted=False)
        for ttl in (0,1,49,51,101):
            msg=tick(0)
            msg['trajectory']['header']['expires_ms']=ttl
            self.assert_brake(create().step(msg),accepted=False if ttl else None)
        invalid=tick(0)
        invalid['ego']['header']['expires_ms']=50
        self.assert_brake(create().step(invalid),accepted=False)

    def test_rebind_only_after_continuous_measured_stop(self):
        new=dict(context(),route=7,segment=1)
        def handoff(i):
            msg=tick(i,phase='preparing',grant=2,run=new)
            msg['permission']['reason']='route_rebind'
            return msg
        ctrl=create()
        ctrl.step(tick(0))
        self.assert_brake(ctrl.step(handoff(1)),accepted=None)
        ctrl=create()
        for i in range(21):
            out=ctrl.step(tick(i,hold='blocked:fixture'))
        self.assertTrue(out['receipt']['stopped'])
        change=ctrl.step(handoff(21))
        self.assert_brake(change,accepted=True)
        self.assertEqual(change['receipt']['header']['context'],new)
        self.assertTrue(ctrl.step(tick(22,grant=3,run=new))['receipt']['accepted'])
        self.assert_brake(ctrl.step(tick(23,grant=4)),accepted=None)

    def test_vehicle_change_refused_before_motion(self):
        with self.assertRaisesRegex(ValueError, "t100_geometry"):
            Controller(context(), dict(t100(), wheelbase=2.), pose(10.))

    def test_identity_replay_time_and_missing_authority(self):
        def changed_header(**changes):
            f = tick(0)
            f["trajectory"]["header"].update(changes)
            return f
        for field, value in context().items():
            with self.subTest(field=field):
                ctx = context()
                ctx[field] = "other" if isinstance(value, str) else value+1
                out = create().step(changed_header(context=ctx))
                self.assert_brake(out, accepted=False)
                self.assertEqual(out["reason"], "lp_context_mismatch")
        for update in (dict(version=2), dict(source="other"), dict(instance="other"),
                       dict(stamp_ms=1), dict(expires_ms=500)):
            with self.subTest(update=update):
                self.assert_brake(create().step(changed_header(**update)), accepted=False)
        ctrl = create()
        ctrl.step(tick(0))
        self.assert_brake(ctrl.step(tick(0)), accepted=False)
        self.assert_brake(ctrl.step(tick(1)), accepted=False)
        self.assert_brake(create().step(dict(tick(0), trajectory=None)), accepted=False)
        missing = tick(0)
        del missing["permission"]["move"]
        self.assert_brake(create().step(missing), accepted=None)
        wrong = tick(0)
        wrong["permission"]["context"]["ego"] = "other"
        self.assert_brake(create().step(wrong), accepted=None)

    def test_wrong_direction_out_of_range_and_non_finite(self):
        for change in (dict(speed=-.01), dict(speed=3.01), dict(pose=pose(-1.))):
            f = tick(0)
            f["trajectory"]["points"][1].update(change)
            self.assert_brake(create().step(f), accepted=False)
        for value in (math.nan, math.inf, True, None, "0"):
            self.assert_brake(create().step(tick(0, speed=value)), accepted=None)
        self.assert_brake(create().step(tick(0, count=1)), accepted=False)
        f = tick(0)
        f["ego"]["pose"]["y"] = .51
        self.assert_brake(create().step(f), accepted=False)

    def test_arrival_needs_measurement_duration_position_yaw_and_hold(self):
        ctrl = create()
        for i in range(21):
            out = ctrl.step(tick(i, x=9.96, hold="goal_hold"))
            self.assertIs(out["receipt"]["at_goal"], i == 20)
            self.assertIs(out["receipt"]["stopped"], i == 20)
        self.assertEqual(out["diagnostics"]["stationary_ms"], 1000)
        self.assertEqual(out["state"], "arrived")
        self.assert_brake(ctrl.step(tick(21, x=9.96)), accepted=False)
        f = tick(0, x=9.95, hold="goal_hold")
        f["ego"]["pose"]["yaw"] = math.radians(8.1)
        self.assert_brake(create().step(f), accepted=False)
        self.assert_brake(create().step(tick(0, x=9.87, hold="goal_hold")), accepted=False)
        over = create().step(tick(0, x=10.09, hold="goal_hold"))
        self.assert_brake(over, accepted=False)
        self.assertEqual(over["reason"], "destination_overshoot")

    def test_stopping_without_stopped_or_arrival(self):
        ctrl = create()
        for i in range(42):
            out = ctrl.step(tick(i, x=9.98, speed=.006 if i == 20 else .005, hold="scene_stop"))
            self.assert_brake(out, accepted=True)
            self.assertIs(out["receipt"]["stopped"], i == 41)
        f = tick(42, x=9.98, hold="goal_hold")
        f["ego"]["measured"] = False
        out = ctrl.step(f)
        self.assert_brake(out, accepted=False)
        self.assertFalse(out["receipt"]["stopped"])

    def test_pause_resume_cancel_and_no_replay(self):
        ctrl = create()
        ctrl.step(tick(0, speed=.3))
        for i in range(1, 22):
            out = ctrl.step(tick(i, phase="stopping", grant=2))
            self.assert_brake(out, accepted=True)
            self.assertIs(out["receipt"]["stopped"], i == 21)
        self.assert_brake(ctrl.step(tick(22, phase="held", grant=2)), accepted=True)
        self.assertGreater(ctrl.step(tick(23, grant=3))["throttle"], 0)
        self.assert_brake(ctrl.step(tick(24, phase="cancelling", grant=4)), accepted=True)
        self.assert_brake(ctrl.step(tick(25, grant=5)), accepted=False)
        for grant in (1, 2, 3):
            ctrl = create()
            ctrl.step(tick(0))
            ctrl.step(tick(1, phase="stopping", grant=2))
            self.assert_brake(ctrl.step(tick(2, grant=grant)), accepted=False)
        ctrl = create()
        ctrl.step(tick(0))
        self.assert_brake(ctrl.step(tick(1, phase="stopping", grant=1)), accepted=False)

    def test_expiry_and_rejected_motion_do_not_prevent_braking(self):
        clock = [0.]
        ctrl = create(lambda: clock[0])
        ctrl.step(tick(0, speed=.5))
        clock[0] = .51
        out = ctrl.step(tick(1, speed=.5))
        self.assert_brake(out, accepted=False)
        self.assertEqual(out["reason"], "c1_lease_expired_or_withheld")
        for i in range(2, 23):
            out = ctrl.step(tick(i, phase="fault", grant=2))
            self.assert_brake(out, accepted=True)
        self.assertTrue(out["receipt"]["stopped"])
        self.assert_brake(ctrl.step(tick(23, grant=3)), accepted=False)

    def test_missing_tick_breaks_stationary_evidence(self):
        ctrl = create()
        ctrl.step(tick(0, phase="stopping"))
        self.assert_brake(ctrl.step(tick(20, phase="stopping")), accepted=False)
        out = ctrl.step(tick(21, phase="fault", grant=2))
        self.assert_brake(out, accepted=True)
        self.assertFalse(out["receipt"]["stopped"])

    def test_zero_profile_never_becomes_a_motion_grant(self):
        out = create().step(tick(0, hold="scene_stop"))
        self.assert_brake(out, accepted=True)
        self.assertFalse(out["diagnostics"]["tracker_executed"])
        f = tick(0, hold="scene_stop")
        f["trajectory"]["points"][0]["speed"] = .1
        self.assert_brake(create().step(f), accepted=False)
        f = tick(0)
        f["trajectory"]["grant"] = 3
        self.assert_brake(create().step(f), accepted=False)
