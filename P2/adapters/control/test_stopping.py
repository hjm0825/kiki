"""Standalone tests. Run python3 -B -m unittest P2.adapters.control.test_stopping."""

from dataclasses import FrozenInstanceError
import math
import unittest

from .stopping import ControlledStop, plan


def sample(**changes):
    values = dict(now_ms=100, speed_mps=1.2664323, previous_speed_mps=1.26812765,
                  available_m=1., authorized=True)
    values.update(changes)
    return values


def next_sample(current, action):
    v = current["speed_mps"]
    return sample(now_ms=current["now_ms"] + 50, previous_speed_mps=v,
                  speed_mps=max(0., v - 3. * action.brake * .05))


class StopTests(unittest.TestCase):
    def check_hard(self, action):
        self.assertEqual((action.mode, action.throttle, action.brake, action.steer),
                         ("hard", 0., 1., 0.))
        self.assertEqual(action.remaining_steps, 0)

    def test_reference_profile_and_clearance(self):
        result = plan(1.2664323, -.033907)
        self.assertEqual(len(result.brakes), 14)
        self.assertAlmostEqual(result.distance_m, .443251305, places=12)
        self.assertAlmostEqual(result.brakes[0], .15564379909706547, places=12)
        ok = ControlledStop().step(**sample(available_m=result.distance_m))
        self.assertEqual(ok.mode, "controlled")
        self.assertEqual(ok.remaining_steps, 14)
        self.assertEqual(ok.required_m, result.distance_m)
        with self.assertRaises(FrozenInstanceError):
            ok.brake = 0.
        for available in (0., .35, math.nextafter(result.distance_m, 0.)):
            stop = ControlledStop()
            action = stop.step(**sample(available_m=available))
            self.check_hard(action)
            self.assertEqual(action.required_m, result.distance_m)
            self.assertIs(stop.step(**next_sample(sample(), action)), action)

    def test_whole_profile_jerk_distance_and_hold(self):
        for speed, previous in ((.0002, .0002), (.0245, .0245), (.075, .076),
                                (.3, .3), (1.2664323, 1.26812765), (2., 2.), (3., 3.)):
            with self.subTest(speed=speed):
                initial = (speed - previous) / .05
                profile = plan(speed, initial)
                self.assertIsNotNone(profile)
                stop = ControlledStop()
                frame = sample(speed_mps=speed, previous_speed_mps=previous)
                acceleration = initial
                traveled = 0.
                for i, brake in enumerate(profile.brakes):
                    frame["available_m"] = profile.distances_left[i]
                    action = stop.step(**frame)
                    self.assertEqual(action.mode, "controlled")
                    self.assertEqual((action.throttle, action.steer), (0., 0.))
                    self.assertEqual(action.brake, brake)
                    self.assertGreater(action.brake, 0.)
                    self.assertLessEqual(action.brake, 1.)
                    self.assertEqual(action.remaining_steps, len(profile.brakes) - i)
                    self.assertAlmostEqual(action.required_m + traveled, profile.distance_m)
                    v = frame["speed_mps"]
                    frame = next_sample(frame, action)
                    after = frame["speed_mps"]
                    self.assertLess(after, v)
                    measured = (after - v) / .05
                    self.assertLessEqual(abs(measured - acceleration) / .05, 10.)
                    acceleration = measured
                    traveled += (v * v - after * after) / (6. * brake)
                self.assertEqual(frame["speed_mps"], 0.)
                self.assertAlmostEqual(traveled, profile.distance_m)
                self.assertLessEqual(abs(acceleration) / .05, 10.)
                for _ in range(3):
                    frame["available_m"] = 0.
                    hold = stop.step(**frame)
                    self.assertEqual((hold.mode, hold.brake, hold.throttle, hold.steer),
                                     ("held", 1., 0., 0.))
                    frame = next_sample(frame, hold)

    def test_missing_faulty_and_reversed_input(self):
        for key, bad in {
                "authorized": (None, False, 1, "yes"),
                "now_ms": (0, -50, 101, 100., True, 2**63),
                "speed_mps": (True, -1., 3.1, math.nan, math.inf, "1", 10**400),
                "previous_speed_mps": (False, -1., 3.1, math.nan, math.inf),
                "available_m": (-.01, math.nan, math.inf, True, "2", 10**400),
        }.items():
            for value in (None, *bad):
                with self.subTest(key=key, value=value):
                    args = sample()
                    if value is None:
                        del args[key]
                    else:
                        args[key] = value
                    self.check_hard(ControlledStop().step(**args))

    def test_no_certified_initial_acceleration(self):
        self.assertIsNone(plan(1., .6))
        self.assertIsNone(plan(1., -3.1))
        self.assertIsNone(plan(0., 0.))
        self.assertIsNone(plan(math.nan, 0.))
        self.assertIsNone(plan(1., math.inf))
        for prev, reason in ((.97, "no_braking_envelope"), (.5, "impossible_acceleration")):
            action = ControlledStop().step(**sample(speed_mps=1., previous_speed_mps=prev))
            self.check_hard(action)
            self.assertEqual(action.reason, reason)

    def test_loss_change_or_discontinuity_latches_hard(self):
        for fault in (dict(now_ms=50), dict(now_ms=100), dict(now_ms=200),
                      dict(authorized=False), dict(available_m=None), dict(available_m=.1),
                      dict(previous_speed_mps=1.2664322), dict(speed_mps=0.),
                      dict(speed_mps=1.2664323), dict(speed_mps=-.001)):
            with self.subTest(fault=fault):
                stop = ControlledStop()
                first = stop.step(**sample())
                self.assertEqual(first.mode, "controlled")
                second = next_sample(sample(), first)
                bad = stop.step(**dict(second, **fault))
                self.check_hard(bad)
                self.assertIs(stop.step(**second), bad)
                self.assertIs(stop.step(**next_sample(second, bad)), bad)

    def test_arrived_zero_with_unavoidable_release_jerk_is_uncertified(self):
        action = ControlledStop().step(**sample(speed_mps=0., previous_speed_mps=.1))
        self.check_hard(action)
        self.assertEqual(action.reason, "no_hold_envelope")

    def test_held_motion_or_lost_evidence_never_restarts(self):
        start = sample(speed_mps=0., previous_speed_mps=0., available_m=0.)
        for fault in (dict(speed_mps=1e-12), dict(authorized=False), dict(available_m=None)):
            stop = ControlledStop()
            hold = stop.step(**start)
            self.assertEqual((hold.mode, hold.brake, hold.throttle, hold.steer),
                             ("held", 1., 0., 0.))
            frame = next_sample(start, hold)
            bad = stop.step(**dict(frame, **fault))
            self.check_hard(bad)
            self.assertIs(stop.step(**next_sample(frame, bad)), bad)


if __name__ == "__main__":
    unittest.main()
