"""Forward-only execution of native trajectory speed with Pure Pursuit/PI."""

from dataclasses import dataclass
import math


def wrap(value):
    return math.atan2(math.sin(value), math.cos(value))


ARRIVAL_DISTANCE_M = 0.15
ARRIVAL_YAW_RAD = math.radians(8)
DESTINATION_STOP_DISTANCE_M = 0.12
OVERSHOOT_DISTANCE_M = 0.08


def destination_errors(state, goal):
    dx, dy = goal[0] - state.x, goal[1] - state.y
    return (math.hypot(dx, dy), abs(wrap(state.yaw - goal[2])),
            dx * math.cos(goal[2]) + dy * math.sin(goal[2]))


def destination_overshot(distance, along):
    return along < -OVERSHOOT_DISTANCE_M and distance < 1.0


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


@dataclass(frozen=True)
class TrackerConfig:
    lookahead_base: float = 1.0
    lookahead_time: float = 0.8
    lookahead_max: float = 2.5
    speed_kp: float = 0.55
    speed_ki: float = 0.25
    throttle_limit: float = 0.45
    steer_rate: float = 1.0

    def validate(self):
        if not all(math.isfinite(v) and v > 0 for v in vars(self).values()):
            raise ValueError('tracker parameters must be finite and positive')
        if self.lookahead_base > self.lookahead_max or self.throttle_limit > 1:
            raise ValueError('invalid lookahead/throttle limits')


class Tracker:
    def __init__(self, config=None):
        self.config = config or TrackerConfig()
        self.config.validate()
        self.integral = 0.0
        self.steer = 0.0
        self.stop_reason = ''

    def reset(self):
        self.integral = self.steer = 0.0
        self.stop_reason = ''

    def step(self, points, state, goal, wheelbase, max_steer, dt=0.05):
        self.stop_reason = ''
        values = [state.x, state.y, state.yaw, state.speed, *goal,
                  wheelbase, max_steer, dt]
        values.extend(v for p in points for v in (p.x, p.y, p.speed))
        if (not all(math.isfinite(v) for v in values) or wheelbase <= 0
                or max_steer <= 0 or not 0 < dt <= 0.2
                or any(p.speed < 0 for p in points) or state.speed < -0.1):
            raise ValueError('invalid geometry/state/trajectory')
        i, t, cte, px, py = projection(points, state.x, state.y)
        if cte > 0.5:
            raise ValueError('cross-track error exceeds 0.5 m')
        cfg = self.config
        lookahead = min(cfg.lookahead_max, cfg.lookahead_base + cfg.lookahead_time * abs(state.speed))
        remaining = lookahead
        tx, ty = px, py
        for p in points[i+1:]:
            length = math.hypot(p.x-tx, p.y-ty)
            if length >= remaining:
                ratio = remaining / max(length, 1e-9)
                tx, ty = tx + ratio*(p.x-tx), ty + ratio*(p.y-ty)
                break
            remaining -= length
            tx, ty = p.x, p.y
        dx, dy = tx-state.x, ty-state.y
        local_x = math.cos(state.yaw)*dx + math.sin(state.yaw)*dy
        local_y = -math.sin(state.yaw)*dx + math.cos(state.yaw)*dy
        if local_x <= 0 or dx*dx + dy*dy < 1e-6:
            raise ValueError('no forward lookahead point')
        angle = math.atan2(2*wheelbase*local_y, dx*dx + dy*dy)
        requested = max(-1.0, min(1.0, -angle / max_steer))  # CARLA right-positive.
        change = cfg.steer_rate * dt
        self.steer += max(-change, min(change, requested-self.steer))
        target = points[i].speed*(1-t) + points[i+1].speed*t
        # Speed planning belongs to the native producer, including near the
        # destination and in its extension. Do not add braking envelopes here.
        if target == 0.0:
            self.stop_reason = 'trajectory_zero_speed'
            self.integral = 0.0
            return 0.0, 1.0, self.steer, target, cte
        error = target - state.speed
        self.integral = max(-0.3, min(0.3, self.integral + error*dt))
        effort = cfg.speed_kp*error + cfg.speed_ki*self.integral
        throttle = min(cfg.throttle_limit, max(0.0, effort))
        brake = min(1.0, max(0.0, -effort*2.0))
        return throttle, brake, self.steer, target, cte
