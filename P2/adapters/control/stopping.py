"""T100 positive-speed braking only. No path, grant, tracker or stop receipt.

The caller must certify the adjacent measured pair, clock, identity, corridor
and permission to perform this safety action on *every* tick. A new event
needs a new ControlledStop. Neither a hard stop nor a hold can resume motion.
"""

from dataclasses import dataclass
from math import fsum, nextafter
from sys import float_info
from typing import Optional, Tuple

_STEP_MS = 50
_DT = _STEP_MS / 1000.
_MAX_SPEED = 3.
_MAX_BRAKING = 3.
_MAX_DELTA = 10. * _DT
_RAMP = .49  # Leave headroom below 10 m/s³ including both edge transitions.
_MAX_STEPS = 32


def _bounded(x, low, high):
    return type(x) in (float, int) and low <= x <= high


@dataclass(frozen=True)
class StopPlan:
    brakes: Tuple[float, ...]
    speeds_after: Tuple[float, ...]
    distances_left: Tuple[float, ...]

    @property
    def distance_m(self):
        return self.distances_left[0]


def _candidate(speed, acceleration, shape, scale):
    brakes, speeds, distances = [], [], []
    for index, weight in enumerate(shape):
        brake = scale * weight / _MAX_BRAKING
        if index == len(shape) - 1:
            # Close the residual using the exact actuator arithmetic. Do not
            # round a positive predicted speed down to "stopped".
            brake = min(1., nextafter(speed / _DT / _MAX_BRAKING, 1.))
        if not 0. < brake <= 1.:
            return None
        demand = -_MAX_BRAKING * brake
        after = max(0., speed + demand * _DT)
        if not after < speed:
            return None
        measured = (after - speed) / _DT
        if abs(measured - acceleration) > _MAX_DELTA:
            return None
        # Integrate the ramp only up to zero, with no reverse motion.
        ramp = min(_DT, (after - speed) / demand)
        distances.append((speed + after) * .5 * ramp + after * (_DT - ramp))
        brakes.append(brake)
        speeds.append(after)
        speed, acceleration = after, measured
    if speed != 0. or abs(acceleration) > _MAX_DELTA:
        return None
    remaining = tuple(fsum(distances[i:]) for i in range(len(distances)))
    if not all(d > 0. for d in remaining):
        return None
    return StopPlan(tuple(brakes), tuple(speeds), remaining)


def plan(speed_mps, acceleration_mps2) -> Optional[StopPlan]:
    """First feasible symmetric 50 ms braking profile, or no certificate."""
    # Allow only floating-point subtraction noise at the acceleration bound.
    if (not _bounded(speed_mps, 0., _MAX_SPEED) or not speed_mps
            or not _bounded(acceleration_mps2, -3. - 1e-12, 3. + 1e-12)):
        return None
    for n in range(1, _MAX_STEPS + 1):
        shape = tuple(min(_MAX_BRAKING, _RAMP * i, _RAMP * (n + 1 - i))
                      for i in range(1, n + 1))
        scale = speed_mps / (_DT * fsum(shape))
        if not 0. < scale <= 1. or abs(scale * shape[0] + acceleration_mps2) > _RAMP:
            continue
        result = _candidate(speed_mps, acceleration_mps2, shape, scale)
        if result is not None:
            return result
    return None


@dataclass(frozen=True)
class StopAction:
    mode: str
    reason: str
    brake: float = 1.
    required_m: Optional[float] = None
    remaining_steps: int = 0  # Includes the current braking tick.
    throttle: float = 0.
    steer: float = 0.


class ControlledStop:
    """One event, one immutable plan. Any failed proof latches full brake."""

    def __init__(self):
        self._hard = None
        self._profile = None
        self._index = 0
        self._last_ms = None
        self._last_speed = None
        self._expected = None

    def _fail(self, reason, required_m=None):
        self._hard = StopAction("hard", reason, required_m=required_m)
        return self._hard

    def step(self, *, now_ms=None, speed_mps=None, previous_speed_mps=None,
             available_m=None, authorized=False) -> StopAction:
        if self._hard is not None:
            return self._hard
        if authorized is not True:
            return self._fail("stop_unauthorized")
        if not _bounded(available_m, 0., float_info.max):
            return self._fail("invalid_clearance")
        if (type(now_ms) is not int or not _STEP_MS <= now_ms < (1 << 63)
                or now_ms % _STEP_MS
                or (self._last_ms is not None and now_ms != self._last_ms + _STEP_MS)):
            return self._fail("invalid_stop_time")
        if (not _bounded(speed_mps, 0., _MAX_SPEED)
                or not _bounded(previous_speed_mps, 0., _MAX_SPEED)):
            return self._fail("invalid_speed_pair")
        if self._last_ms is not None:
            if previous_speed_mps != self._last_speed:
                return self._fail("discontinuous_measurement")
            if speed_mps != self._expected:
                return self._fail("motion_after_stop" if self._expected == 0.
                                  else "unexpected_brake_response")
        self._last_ms, self._last_speed = now_ms, speed_mps
        initial = (speed_mps - previous_speed_mps) / _DT
        if abs(initial) > _MAX_BRAKING + 1e-12:
            return self._fail("impossible_acceleration")
        if speed_mps == 0.:
            if abs(initial) > _MAX_DELTA:
                return self._fail("no_hold_envelope")
            self._expected = 0.
            return StopAction("held", "zero_speed", required_m=0.)
        if self._profile is None:
            self._profile = plan(speed_mps, initial)
            if self._profile is None:
                return self._fail("no_braking_envelope")
        profile, i = self._profile, self._index
        required = profile.distances_left[i]
        if available_m < required:
            return self._fail("insufficient_clearance", required)
        self._expected = profile.speeds_after[i]
        self._index += 1
        return StopAction("controlled", "braking", profile.brakes[i], required,
                          len(profile.brakes) - i)
