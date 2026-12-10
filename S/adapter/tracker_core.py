"""Task identity and trajectory measurements shared with the controller."""
from dataclasses import dataclass
import math


def fresh(stamp, received, sim, wall, timeout=0.5):
    return (all(math.isfinite(v) for v in (stamp, received, sim, wall))
            and -1e-6 <= sim - stamp <= timeout and 0 <= wall - received <= timeout)


class LeaseGate:
    def __init__(self, epoch, task):
        self.epoch, self.task = epoch, task
        self.sequence = -1
        self.stamp = self.wall = -math.inf
        self.enabled = False
        self.started = False
        self.closed = False
        self.confirming_renewal = False
        self.last_receipt_reason = 'no_receipt'

    def reset(self, epoch, task):
        self.__init__(epoch, task)

    def receive(self, epoch, task, sequence, enabled, stamp, sim, wall, *, suspended=False):
        # Source-owned observation of the original short-circuit guards.
        # This field never participates in lease validity or control decisions.
        if epoch != self.epoch or task != self.task:
            self.last_receipt_reason = 'context_mismatch'
            return False
        if sequence <= self.sequence:
            self.last_receipt_reason = 'sequence_not_increasing'
            return False
        if not fresh(stamp, wall, sim, wall):
            if not all(math.isfinite(value) for value in (stamp, sim, wall)):
                self.last_receipt_reason = 'non_finite'
            elif sim - stamp < -1e-6:
                self.last_receipt_reason = 'future_stamp'
            else:
                self.last_receipt_reason = 'stale_on_arrival'
            return False
        if self.started and not self.closed:
            consecutive = sequence == self.sequence + 1 and stamp > self.stamp
            if not fresh(self.stamp, self.wall, sim, wall):
                # The scene publishes every 0.1 simulation seconds. A slow world
                # step can exhaust wall time without losing a single grant.
                # Brake until two consecutive, advancing source grants arrive.
                if self._only_wall_expired(sim, wall) and consecutive:
                    self.confirming_renewal = True
                else:
                    self.closed = True
            elif self.confirming_renewal:
                if consecutive:
                    self.confirming_renewal = False
                else:
                    self.closed = True
        self.sequence, self.stamp, self.wall = sequence, stamp, wall
        # A user hold is renewed with the same epoch, task and increasing
        # sequence. Expiry and ordinary terminal disable still latch closed.
        if self.started and not (enabled or suspended):
            self.closed = True
        self.started |= enabled or suspended
        self.enabled = enabled and not suspended and not self.closed and not self.confirming_renewal
        self.last_receipt_reason = 'accepted'
        return True

    def valid(self, sim, wall):
        current = fresh(self.stamp, self.wall, sim, wall)
        if self.started and not current:
            self.enabled = False
            if not self._only_wall_expired(sim, wall):
                self.closed = True
        return current and self.enabled and not self.closed

    def _only_wall_expired(self, sim, wall):
        return wall-self.wall > 0.5 and fresh(self.stamp, wall, sim, wall)


@dataclass(frozen=True)
class Point:
    x: float
    y: float
    speed: float


@dataclass(frozen=True)
class State:
    x: float
    y: float
    yaw: float
    speed: float


def projection(points, x, y):
    """Return nearest segment, fraction, distance and projected coordinates."""
    if len(points) < 2:
        raise ValueError('trajectory needs two points')
    candidates = []
    for i, (a, b) in enumerate(zip(points, points[1:])):
        dx, dy = b.x - a.x, b.y - a.y
        norm = dx * dx + dy * dy
        if norm < 1e-12:
            continue
        t = max(0.0, min(1.0, ((x-a.x)*dx + (y-a.y)*dy) / norm))
        px, py = a.x + t*dx, a.y + t*dy
        candidates.append((math.hypot(x-px, y-py), i, t, px, py))
    if not candidates:
        raise ValueError('degenerate trajectory')
    distance, i, t, px, py = min(candidates)
    return i, t, distance, px, py


def trajectory_speed(points, state):
    """Interpolate the native speed at the measured trajectory projection."""
    i, t, *_ = projection(points, state.x, state.y)
    return points[i].speed * (1-t) + points[i+1].speed * t
