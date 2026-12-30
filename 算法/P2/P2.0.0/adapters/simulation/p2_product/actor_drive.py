"""P2-only script vehicle traction contact and independent local readback.

Use class LocalOwner(DriveOwnerMixin, OriginalOwner): pass. Before step 0,
call owner.bind_drive(actor_id, created_ms=0), then source=DriveSource(owner,
receiver). Every 50 ms, in this order:
  1. packet = owner.step(...)                    # unchanged S physics and contacts
  2. actors = receiver.accept(...)              # unchanged S independent check
  3. Optional owner.open_drive(ms, receiver, token=..., epoch=..., actor_id=...,
     created_ms=...) on the measured positive -> zero edge only. Save its receipt
     privately. No traction probe, brake command or synthetic entity is generated.
  4. raw = source.sample(ms)                    # private, not sensor input
  5. sample, log = sensor.step(ms, state, actors)
  6. status = source.project(ms, log)           # independent source or None

Only status may leave the source. Its validity is [source_ms, expires_ms).
No command, receipt, label, world pose, route or future intent is projected.
The consumer must independently verify provenance and current track binding.
"""
from dataclasses import asdict, dataclass
import math

from adapter import editable_world, script_actor
from adapter.adapter_core import map_to_base, oriented_box_corners
from adapter.visibility import View, clip, shadow, track_rect, unblocked, value, world_point
from first_cases import observation

STEP = 50
_FIELDS = ('x', 'y', 'yaw', 'speed', 'length', 'width', 'height')
_BASE = script_actor.BASE['vehicle']


def _tick(ms):
    return type(ms) is int and ms >= 0 and ms % STEP == 0


def _finite(x):
    try:
        return type(x) in (int, float) and math.isfinite(x)
    except OverflowError:
        return False


@dataclass(frozen=True)
class _Binding:
    token: str
    epoch: int
    actor_id: int
    created_ms: int

    def valid(self):
        return (type(self.token) is str and bool(self.token)
                and type(self.epoch) is int and self.epoch > 0
                and type(self.actor_id) is int and _BASE < self.actor_id < _BASE + (1 << 29)
                and _tick(self.created_ms))

    def matches(self, host):
        return (type(host.token) is str and host.token == self.token and
                type(host.epoch) is int and host.epoch == self.epoch)

    def entity(self, actor, ms):
        return (type(actor) is dict and actor.get('kind') == 'vehicle' and actor.get('source') == 'S'
                and type(actor.get('id')) is int and actor['id'] == self.actor_id
                and type(actor.get('script_id')) is int and actor['script_id'] == self.actor_id - _BASE
                and _tick(actor.get('created_ms')) and actor['created_ms'] == self.created_ms
                and _tick(actor.get('source_ms')) and actor['source_ms'] == ms >= self.created_ms
                and all(_finite(actor.get(k)) for k in _FIELDS) and actor['speed'] >= 0
                and min(actor['length'], actor['width'], actor['height']) > 0)


class _TractionContact:
    """One physical state variable controls execution and is sampled separately."""
    def __init__(self):
        self.closed = True

    def open(self):
        self.closed = False


def _paired(owner, receiver, key, ms):
    if not (_tick(ms) and key.matches(owner) and key.matches(receiver)
            and _tick(owner.previous) and owner.previous == ms
            and _tick(receiver.last) and receiver.last == ms):
        return None
    actor = owner.live.get(key.actor_id)
    check = receiver.live.get(key.actor_id)
    if (actor is check or not key.entity(actor, ms) or not key.entity(check, ms)
            or any(actor[k] != check[k] for k in _FIELDS)):
        return None
    return actor


class DriveOwnerMixin:
    """Bind one script instance. Other actors and the base S protocol are unchanged."""

    def bind_drive(self, actor_id, created_ms=0):
        key = _Binding(self.token, self.epoch, actor_id, created_ms)
        if not key.valid() or self.previous is not None or hasattr(self, '_drive_key'):
            raise ValueError('drive binding must be unique, valid and before step 0')
        self._drive_key = key
        self._drive_contact = _TractionContact()
        self._drive_reader = None
        self._drive_before = None
        self._drive_request_ms = None

    def step(self, ms, *args, **kwargs):
        key = self._drive_key
        old = self.live.get(key.actor_id)
        self._drive_before = old['speed'] if key.entity(old, ms - STEP) else None
        return super().step(ms, *args, **kwargs)

    def execute(self, command, actors, ego, ms, requested_ms):
        key = self._drive_key
        if (command['op'] == 'script' and command.get('kind') == 'vehicle'
                and command.get('speed', 0) > 0 and editable_world.object_id(command) == key.actor_id
                and key.matches(self) and key.entity(self.live.get(key.actor_id), ms)
                and self._drive_contact.closed is not True):
            # S script vehicles move only on a positive speed setpoint. Leave
            # zero speed, relocation and removal semantics to the original owner.
            return 'drive_circuit_open'
        return super().execute(command, actors, ego, ms, requested_ms)

    def open_drive(self, ms, receiver, *, token, epoch, actor_id, created_ms):
        """One explicit, generation-bound attempt. No reply is used as telemetry."""
        request = _Binding(token, epoch, actor_id, created_ms)
        source = self._drive_reader
        actor = _paired(self, receiver, self._drive_key, ms)
        error = ''
        if not request.valid() or request != self._drive_key:
            error = 'drive_instance_mismatch'
        elif source is None or receiver is not source.receiver or actor is None or source.last != ms - STEP:
            error = 'drive_unconfirmed_tick'
        elif self._drive_request_ms is not None:
            error = 'drive_duplicate'
        elif (self._drive_before is None or self._drive_before <= 0 or actor['speed'] != 0
              or not actor.get('route') or self._drive_contact.closed is not True):
            error = 'drive_no_stop_edge'
        else:
            self._drive_request_ms = ms
            self._drive_contact.open()
            if self._drive_contact.closed is not False:
                error = 'drive_contact_not_open'
        return dict(**asdict(request), requested_ms=ms,
                    effective_ms=None if error else ms, error=error)


@dataclass(frozen=True)
class _Reading:
    source_ms: int
    connected: bool
    x: float
    y: float
    yaw: float
    speed: float
    length: float
    width: float
    height: float

    @property
    def pose(self):
        return self.x, self.y, self.yaw


def _visible(log, reading, actor_id, ego):
    """Require a same-tick, unique, unperturbed full S return for this vehicle."""
    ms = reading.source_ms
    if not (type(log) is dict and log.get('source') == 'S' and log.get('state') == 'observed'
            and log.get('mode') == 'ideal' and log.get('override') is None
            and log.get('sample_event') is None and log.get('discarded') == []
            and log.get('transitions') == []):
        return False
    pose = log.get('pose')
    if not (type(pose) is dict and all(_finite(pose.get(k)) and pose[k] == getattr(ego, k, None)
                                       for k in ('x', 'y', 'yaw'))):
        return False
    capture, objects = log.get('capture'), log.get('objects')
    if not (type(capture) is dict and type(objects) is list and
            all(type(obj) is dict and type(obj.get('id')) is int for obj in objects)):
        return False
    times = (log.get('sample_ms'), log.get('delivered_ms'), capture.get('ms'), capture.get('due_ms'))
    expiry = log.get('expires_ms')
    if not (all(_tick(t) and t == ms for t in times) and _tick(expiry) and expiry > ms
            and _tick(capture.get('expires_ms')) and capture['expires_ms'] == expiry
            and capture.get('missed') == [] and capture.get('false_ids') == []
            and capture.get('offsets_m') == {}):
        return False
    ids = [obj['id'] for obj in objects]
    observed = capture.get('ids')
    if not (type(observed) is list and all(type(i) is int for i in observed)
            and ids == observed and len(set(ids)) == len(ids) and actor_id in ids):
        return False
    obj = objects[ids.index(actor_id)]
    # A full footprint reconstructed from sensor polygons has rounding noise.
    return (obj.get('kind') == 'vehicle' and obj.get('speed') == reading.speed
            and all(_finite(obj.get(k)) and abs(obj[k] - getattr(reading, k)) <= 1e-8
                    for k in _FIELDS))


def _unobstructed(owner, receiver, actor_id, ms, view, log):
    """Reconstruct S geometry from the current accepted actors only.

    Q22.14 uses an ideal, opaque, rectangular sensor. The P2 trigger forbids
    external native traffic in this world. Do not infer a clear sight line
    from the size of the sensor-fitted track or from reported IDs alone.
    """
    ego = receiver.last_pose
    if not (view.opaque and not view.debug and not view.exclusions and len(view.bounds) == 4
            and owner.live.keys() == receiver.live.keys()
            and all(_finite(getattr(ego, k, None)) and getattr(ego, k) == getattr(owner.last_pose, k, None)
                    for k in ('x', 'y', 'yaw'))):
        return False
    boxes, masks = {}, {}
    for key, item in owner.live.items():
        if type(item) is not dict:
            return False
        binding = _Binding(owner.token, owner.epoch, key, item.get('created_ms'))
        if not binding.valid() or _paired(owner, receiver, binding, ms) is None:
            return False
        pos = map_to_base((item['x'], item['y']), ego)
        box = oriented_box_corners(*pos, item['yaw'] - ego.yaw, item['length']/2, item['width']/2)
        if not all(_finite(v) for p in box for v in p):
            return False
        boxes[key] = box
        if clip(box, view.bounds):
            masks[key] = shadow(view.origin, box)
    # Match S View.observe: hidden masks do not split other visible fragments.
    masks = {k: masks[k] for k in sorted(masks)}
    masks = {k: mask for k, mask in masks.items() if unblocked([boxes[k]], k, masks)}
    target = boxes[actor_id]
    if any(value(plane, p) < 0 for plane in view.bounds for p in target):
        return False
    if any(clip(target, mask) for k, mask in masks.items() if k != actor_id):
        return False
    # Match current IDs and the entire reported visible geometry. Clipped side
    # vehicles are allowed, but cannot be substituted for the bound vehicle.
    index = 0
    for key, box in boxes.items():
        parts = unblocked(view.inside(box), key, masks)
        if not parts:
            continue
        if index >= len(log['objects']):
            return False
        observed, actor = log['objects'][index], owner.live[key]
        centre, length, width = track_rect(parts, actor['yaw'] - ego.yaw)
        x, y = world_point(centre, ego)
        expected = (x, y, actor['yaw'], actor['speed'], length, width, actor['height'])
        if (observed['id'] != key or observed.get('kind') != actor['kind']
                or any(not _finite(observed.get(k)) or not _finite(v)
                       or abs(observed[k] - v) > 1e-8 for k, v in zip(_FIELDS, expected))):
            return False
        index += 1
    return index == len(log['objects'])


class DriveSource:
    """Read the actual contact and two independently advanced instances.

    Missing world identity breaks the chain for the rest of this binding.
    Missing sensor data only suppresses that projection. No cached projection
    survives a step. A changed pose after opening invalidates open telemetry.
    """
    def __init__(self, owner, receiver):
        key = owner._drive_key
        if (owner._drive_reader is not None or owner.previous is not None or
                receiver.last != -STEP or not key.matches(owner) or not key.matches(receiver)):
            raise ValueError('drive source needs the matching fresh owner and receiver')
        self.owner, self.receiver = owner, receiver
        self._key, self._contact = key, owner._drive_contact
        self.last = -STEP
        self._reading = None
        self._previous = None
        self._broken = False
        self._view = View(observation())
        owner._drive_reader = self

    def _read(self, ms):
        actor = _paired(self.owner, self.receiver, self._key, ms)
        contact = self._contact.closed
        if (actor is None or type(contact) is not bool or self.owner._drive_contact is not self._contact
                or self.owner._drive_key is not self._key or self.owner._drive_reader is not self):
            return None
        return _Reading(ms, contact, *(actor[k] for k in _FIELDS))

    def sample(self, ms):
        """Once after accept and optional actuation. Never inspects a command or receipt."""
        if not _tick(ms) or ms != self.last + STEP:
            self._broken = True
            raise ValueError(f'drive source tick {ms!r} after {self.last}')
        now = self._read(ms)
        old = self._reading
        self.last, self._previous, self._reading = ms, old, now
        if now is None:
            if ms >= self._key.created_ms:
                self._broken = True
            return None
        if not now.connected:
            # First open sample may include movement on the completed interval.
            # Later intervals must have zero speed and exactly unchanged pose.
            if (now.speed != 0 or old is None or
                    (old.connected and old.speed <= 0) or
                    (not old.connected and old.pose != now.pose)):
                self._broken = True
        elif old is not None and not old.connected:
            self._broken = True
        return dict(**asdict(self._key), **asdict(now), sequence=ms // STEP + 1,
                    expires_ms=ms + STEP, continuous=not self._broken)

    def project(self, ms, log):
        """Return only a same-tick source projection. Never trust a mutable raw record."""
        now, old = self._reading, self._previous
        if (self._broken or now is None or old is None or not _tick(ms) or self.last != ms
                or now.connected != old.connected):
            return None
        if self._read(ms) != now:
            self._broken = True
            return None
        if not _visible(log, now, self._key.actor_id, self.receiver.last_pose):
            return None
        if not _unobstructed(self.owner, self.receiver, self._key.actor_id, ms, self._view, log):
            return None
        return dict(**asdict(self._key), source_ms=ms, expires_ms=ms + STEP,
                    sequence=ms // STEP + 1, connected=now.connected,
                    speed_mps=now.speed, displacement_m=math.hypot(now.x - old.x, now.y - old.y))
