"""Brake-only, closed-domain interlock for the certified S T100 profile.

A view is made from the actual S sensor *before* the planning transport.
This is a separate consumer of the very same sensor, not a second sensor.
It cannot enable a trajectory. Loss of either its observation or its
preconditions permanently selects full brake for the current stop.
"""
from hashlib import sha256
import json
import math

from . import contract as c
from .stopping import ControlledStop

# A failed attempted handover is distinct from loss of the active fix.
# Only the certified empty S pilot corridor has these simulated sources.
HANDOVER = frozenset({("fault","localization_fault"), ("fault","localization_identity"),
                      ("fault","localization_not_confirmed")})

ELIGIBLE = HANDOVER | frozenset({
    ("stopping", "stopping_for_pause"),
    ("stopping", "takeover_suspension"),
    ("cancelling", "cancellation_pending:cancel"),
    ("fault", "perception_invalid_or_expired"),
    ("fault", "planner_timeout"),
    ("fault", "planner_exit"),
})


def digest(obj):
    return sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def in_domain(events):
    """Validate *all* future scenario inputs at setup. Never forward them.

    This guarantee covers only closed, prevalidated S environments with no
    live editing and no native traffic. During up to .9 s an actor of radius
    1 m can move at most 2.7 m. Even a new actor starting at |dy| >= 5.5 m
    stays clear of the 0.1 m centre band and the vehicle (< .73 m half-width).
    Initial static objects are at most 3.2 m in radius. A complete empty
    sensor box extends 5 m aft, 10 m laterally and 25 m ahead. No clipping
    or advance knowledge of the simulated actors enters brake selection.
    """
    try:
        for event in events:
            item = event["command"]
            if item["op"] != "add" or event["at_ms"] < 0:
                return False
            radius = math.hypot(c.number(item["length"]), c.number(item["width"])) / 2
            speed = c.number(item.get("speed", 0.))
            if item["length"] <= 0 or item["width"] <= 0 or not 0 <= speed <= 3:
                return False
            if radius > (1. if speed > 0 or event["at_ms"] else 3.2):
                return False
            if event["at_ms"] and abs(c.number(item["y"]) - 330.) < 5.5:
                return False
        return True
    except (TypeError, ValueError, KeyError, OverflowError):
        return False


class Corridor:
    """A restricted straight section in the signed S site. No scenario keys."""

    @classmethod
    def bind(cls, graph, sensor, vehicle):
        try:
            return cls(graph, sensor, vehicle)
        except (KeyError, IndexError, ValueError, TypeError, OverflowError):
            return None

    def __init__(self, graph, sensor, vehicle):
        edge, = graph["edges"]
        a, b = [c.pose(p) for p in edge["center"]]
        layout = (edge["id"], a, b, edge["left"], edge["right"])
        c.require(layout in (("static", (140.,330.,0.), (220.,330.,0.), 4.5, 1.5),
                             ("pilot_straight", (160.,370.,0.), (240.,370.,0.), 3., 3.)) and
                  edge["closed"] is False and edge["speed_limit"] == 1.5 and
                  all(l==edge["left"] and r==edge["right"] for _,l,r in edge.get("widths",[])),
                  "uncertified_stop_segment")
        self.x0,self.y0,self.x1=a[0],a[1],b[0]
        c.require(vehicle["brake_mps2"] == 3. and 0 < vehicle["front"] < 1.77 and
                  0 < vehicle["rear"] < .82 and 0 < vehicle["left"] < .73 and
                  0 < vehicle["right"] < .73, "uncertified_stop_vehicle")
        required = dict(mode="ideal", front_m=25., rear_m=5., left_m=10., right_m=10.,
                        fov_deg=360., blind_m=0., x_m=0., y_m=0., yaw_deg=0., hz=20,
                        delay_ms=0, noise_m=0., false_rate=0., miss_rate=0., ttl_ms=500)
        c.require(all(type(sensor[k]) is not bool and sensor[k] == v for k, v in required.items()),
                  "uncertified_stop_observation")
        self.signature = digest(dict(graph=graph, sensor=sensor, vehicle=vehicle))
        self.front, self.rear = vehicle["front"], vehicle["rear"]

    def view(self, frame, observed, permission):
        """Require a positive current S empty observation, never a missing packet."""
        if (permission["phase"], permission["reason"]) not in ELIGIBLE or permission["move"]:
            return None
        try:
            if ((permission["phase"],permission["reason"]) in HANDOVER or
                    (permission["reason"]=="stopping_for_pause" and frame.get("localization"))):
                tr=frame["localization"]
                sample=tr["active_sample"]
                if not (self.y0==370. and tr.get("moving_switch") is True and
                        tr["active_mode"]==tr["active_before"]==sample["mode"]
                        and sample["mode"] in ("outdoor","indoor") and sample["quality"] is True
                        and sample["source_ms"]==frame["sim_ms"] and len(sample["map_pose"])==3
                        and all(abs(c.number(sample["map_pose"][i])-c.number(frame[k]))<1.e-7
                                for i,k in enumerate(("x","y","yaw")))):
                    return None
            log = frame["observation"]
            now, context = frame["sim_ms"], permission["context"]
            seq = now // c.STEP_MS + 1
            cap = log["capture"]
            h = observed["header"]
            c.check_header(h, context, "perception", now, seq - 1)
            if not (observed["complete"] is True and observed["objects"] == [] and
                    h["sequence"] == seq and log["source"] == "S" and log["mode"] == "ideal" and
                    log["state"] == "empty" and log["objects"] == [] and log["override"] is None and
                    log["sample_ms"] == log["delivered_ms"] == cap["ms"] == cap["due_ms"] == now and
                    cap["expires_ms"] == log["expires_ms"] == now + 500 and
                    cap["missed"] == cap["ids"] == cap["false_ids"] == [] and
                    cap["offsets_m"] == {} and log["discarded"] == [] and
                    c.pose(log["pose"]) == (frame["x"], frame["y"], frame["yaw"])):
                return None
            return dict(header=dict(h, source="stop_monitor"), grant=permission["grant"],
                        pose=dict(log["pose"]), sample_expires_ms=log["expires_ms"],
                        profile_sha256=self.signature)
        except (KeyError, TypeError, ValueError, IndexError, OverflowError):
            return None

    def distance(self, frame):
        u, v, e = frame["permission"], frame.get("stop_view"), frame["ego"]
        now = frame["now_ms"]
        if ((u["phase"],u["reason"]) in HANDOVER and self.y0!=370.):
            return None
        if (not v or u["move"] or (u["phase"], u["reason"]) not in ELIGIBLE or
                not e["measured"] or frame["trajectory"] is not None):
            return None
        try:
            h, seq = v["header"], now // c.STEP_MS + 1
            c.check_header(h, u["context"], "stop_monitor", now, seq - 1)
            c.check_header(e["header"], u["context"], "vehicle", now, seq - 1)
            x, y, yaw = c.pose(e["pose"])
            if (v["profile_sha256"] != self.signature or v["grant"] != u["grant"] or
                    h["sequence"] != seq or e["header"]["sequence"] != seq or
                    v["sample_expires_ms"] != now + 500 or c.pose(v["pose"]) != (x, y, yaw) or
                    abs(y - self.y0) > .1 or abs(yaw) > 1e-6 or not 0 <= e["speed"] <= 1.5 or
                    x < self.x0 + self.rear + .12):
                return None
            # At zero steer the full swept envelope remains inside this
            # straight strip. .02 m covers alignment and numerical allowance.
            return min(25., self.x1 - x) - self.front - .12
        except (KeyError, TypeError, ValueError, OverflowError):
            return None


class BrakeMonitor:
    """Recompute locally at each end. A missing permission never arms a stop."""

    def __init__(self, corridor=None):
        self.corridor = corridor
        self.previous = self.event = self.policy = None

    def step(self, frame, *, healthy=True):
        p, e, ms = frame["permission"], frame["ego"], frame["now_ms"]
        previous = self.previous
        self.previous = (ms, e["speed"], p["grant"], p["move"], p["context"])
        if p["move"]:
            self.event = self.policy = None
            return None
        key = p["grant"], p["phase"], p["reason"]
        first = self.policy is None
        if first:
            self.event = key
            self.policy = ControlledStop()
        available = self.corridor.distance(frame) if self.corridor else None
        valid = bool(healthy and previous and previous[0] + c.STEP_MS == ms and
                     previous[4] == p["context"] and self.event == key and
                     (not first or (previous[3] and previous[2] < p["grant"])) and
                     available is not None and available > 0.)
        action = self.policy.step(now_ms=ms, speed_mps=e["speed"],
                    previous_speed_mps=previous[1] if previous else None,
                    available_m=available, authorized=valid)
        if action.remaining_steps > 18:
            action = self.policy.step(authorized=False)
        return dict(mode=action.mode, reason=action.reason, required_m=action.required_m,
                    remaining_steps=action.remaining_steps, available_m=available, brake=action.brake)
