"""From G-work run S/venv/bin/python -B P2/tests/test_stopping_envelope.py.

Use the actual T100 integrator only. No world, tracker, scene or ROS process.
"""

import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'S/maps'), str(ROOT / 'S'), str(ROOT / 'S/tools/tad_sim')]

from P2.adapters.control.stopping import ControlledStop
from P2.adapters.simulation.plant import State, advance, SPEC, STEP


DT = STEP / 1000.
RESERVE = .1  # Deducted by the caller for these boundary tests only.


def position(speed):
    return State(0., 0., 0., speed)


def command(stop, now, current, previous, net, allowed=True):
    return stop.step(now_ms=now, speed_mps=current.speed, previous_speed_mps=previous,
                     available_m=net, authorized=allowed)


def apply(current, action):
    cmd = dict(throttle=action.throttle, brake=action.brake, steer=action.steer)
    state, yaw_rate, acceleration, angle = advance(current, cmd, DT)
    return state, acceleration


class PhysicalEnvelope(unittest.TestCase):
    def assert_hard(self, action):
        self.assertEqual((action.mode, action.brake, action.throttle, action.steer),
                         ('hard', 1., 0., 0.))

    def test_frozen_model(self):
        self.assertEqual(STEP, 50)
        self.assertEqual(SPEC['kinematics']['brake_deceleration_mps2'], 3.)
        self.assertEqual(SPEC['kinematics']['maximum_speed_mps'], 3.)

    def test_measured_speed_and_acceleration_grid(self):
        longest = farthest = peak = controlled = hard = held = 0
        for hundredths in range(301):
            v = hundredths / 100.
            for a in (-3., -.6, -.15, 0., .125, .15, .45, .6, 3.):
                previous = v - a * DT
                if not 0. <= previous <= 3.:
                    continue
                with self.subTest(speed=v, prior_acceleration=a):
                    stop = ControlledStop()
                    current = position(v)
                    now = STEP
                    prior_a = (v - previous) / DT
                    action = command(stop, now, current, previous, 3.)
                    if action.mode == 'hard':
                        self.assert_hard(action)
                        self.assertNotEqual(a, 0.)
                        hard += 1
                        continue
                    if v == 0.:
                        self.assertEqual((action.mode, action.brake), ('held', 1.))
                        held += 1
                        continue
                    self.assertEqual(action.mode, 'controlled')
                    self.assertLess(a, .5)
                    controlled += 1
                    length, ticks = action.required_m, action.remaining_steps
                    self.assertLessEqual(ticks, 32)
                    self.assertAlmostEqual(length, .5 * v * ticks * DT, places=12)
                    for i in range(ticks):
                        self.assertEqual(action.mode, 'controlled')
                        self.assertEqual((action.throttle, action.steer), (0., 0.))
                        self.assertGreater(action.brake, 0.)
                        self.assertLessEqual(action.brake, 1.)
                        self.assertEqual(action.remaining_steps, ticks - i)
                        self.assertAlmostEqual(current.x + action.required_m, length, places=12)
                        previous = current.speed
                        current, actual_a = apply(current, action)
                        self.assertLess(current.speed, previous)
                        self.assertGreaterEqual(current.speed, 0.)
                        self.assertEqual((current.y, current.yaw), (0., 0.))
                        jerk = abs(actual_a - prior_a) / DT
                        self.assertLessEqual(jerk, 10.)
                        peak = max(peak, jerk)
                        prior_a = actual_a
                        now += STEP
                        action = command(stop, now, current, previous, 3. - current.x)
                    self.assertEqual(current.speed, 0.)
                    self.assertEqual((action.mode, action.brake), ('held', 1.))
                    self.assertAlmostEqual(current.x, length, places=12)
                    held_state, rest_a = apply(current, action)
                    self.assertEqual(held_state, current)
                    self.assertEqual(rest_a, 0.)
                    self.assertLessEqual(abs(rest_a - prior_a) / DT, 10.)
                    peak = max(peak, abs(rest_a - prior_a) / DT)
                    longest = max(longest, now - STEP)
                    farthest = max(farthest, current.x)
        self.assertGreaterEqual(controlled, 300)
        self.assertGreater(hard, 0)
        self.assertGreater(held, 0)
        self.assertEqual(longest, 1600)
        self.assertAlmostEqual(farthest, 2.4, places=12)
        self.assertLessEqual(peak, 9.8 + 1e-10)
        if __name__ == '__main__':
            print(f'controlled={controlled} hard={hard} held={held} '
                  f'max_ms={longest} max_m={farthest:.12f} max_jerk={peak:.12f}')

    def test_deducted_reserve_and_next_tick_failure(self):
        v, previous = 1.2664323, 1.26812765
        initial = position(v)
        distance = .443251305
        for gap in (0., RESERVE - 1e-9, RESERVE, RESERVE + distance - 1e-9):
            self.assert_hard(command(ControlledStop(), STEP, initial, previous, gap - RESERVE))
        gap = RESERVE + distance + 1e-9
        stop = ControlledStop()
        current = initial
        for i in range(1, 15):
            action = command(stop, STEP * i, current, previous, gap - RESERVE - current.x)
            self.assertEqual(action.mode, 'controlled')
            previous = current.speed
            current, _ = apply(current, action)
            self.assertGreaterEqual(gap - current.x, RESERVE)
        self.assertEqual(current.speed, 0.)
        self.assertAlmostEqual(current.x, distance)
        for authorized, net in ((False, 3.), (True, .1)):
            stop = ControlledStop()
            action = command(stop, STEP, initial, 1.26812765, 1.)
            second, _ = apply(initial, action)
            hard = command(stop, STEP * 2, second, v, net, authorized)
            self.assert_hard(hard)
            third, actual_a = apply(second, hard)
            self.assertAlmostEqual(actual_a, -3.)
            self.assertIs(command(stop, STEP * 3, third, second.speed, 3.), hard)

    def test_net_tenth_metre_and_last_50_ms(self):
        first = command(ControlledStop(), STEP, position(.49), .49, .1)
        self.assertEqual(first.mode, 'controlled')
        self.assertAlmostEqual(first.required_m, .098)
        self.assert_hard(command(ControlledStop(), STEP, position(.5), .5, .1))
        stop = ControlledStop()
        current = position(.0245)
        action = command(stop, STEP, current, current.speed, .1)
        self.assertEqual((action.mode, action.remaining_steps), ('controlled', 1))
        stopped, deceleration = apply(current, action)
        self.assertEqual(stopped.speed, 0.)
        self.assertAlmostEqual(stopped.x, .0006125)
        self.assertAlmostEqual(deceleration / DT, -9.8)
        hold = command(stop, STEP * 2, stopped, current.speed, 0.)
        self.assertEqual((hold.mode, hold.brake), ('held', 1.))
        at_rest, release = apply(stopped, hold)
        self.assertEqual(at_rest, stopped)
        self.assertAlmostEqual((release - deceleration) / DT, 9.8)
        moved = State(stopped.x, 0., 0., .000001)
        fault = command(stop, STEP * 3, moved, stopped.speed, .1)
        self.assert_hard(fault)
        self.assertEqual(fault.reason, 'motion_after_stop')
        self.assertIs(command(stop, STEP * 4, stopped, moved.speed, .1), fault)


if __name__ == '__main__':
    unittest.main()
