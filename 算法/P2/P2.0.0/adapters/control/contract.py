"""Simulator-only boundary for the version 1 values in contracts.hpp."""

from array import array
import math

PROFILE = "S/T100/map-ENU/rear-axle/Ackermann/forward/metres-radians-ms"
VERSION = 1
STEP_MS = 50
TTL_MS = 100
REVISIONS = ("epoch", "stage", "map", "scene", "vehicle", "route", "segment", "composition")
UINT64_MAX = (1 << 64) - 1
TIME_MAX = (1 << 63) - 1


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def fields(obj, *keys):
    require(isinstance(obj, dict) and obj.keys() == set(keys), "invalid_fields_" + keys[0])


def integer(value, limit=UINT64_MAX, minimum=1):
    require(type(value) is int and minimum <= value <= limit, "invalid_integer")
    return value


def text(value, size=512, *, empty=False):
    require(type(value) is str and (value or empty) and "\0" not in value
            and len(value.encode("utf-8")) <= size, "invalid_text")
    return value


def number(value):
    # ROS float64 conversion must not turn nulls, booleans or strings into measurements.
    if type(value) is float and math.isfinite(value):
        return value
    require(type(value) is int and math.isfinite(value), "invalid_number")
    return float(value)


def context(obj):
    fields(obj, "ego", "task", *REVISIONS)
    text(obj["ego"], 128)
    text(obj["task"], 256)
    for key in REVISIONS:
        integer(obj[key])
    return obj.copy()


def pose(obj):
    # Exact shape, including rejection of any extra key. Avoid allocating a
    # set and a generator per pose on both sides of the simulation service.
    if (type(obj) is not dict or len(obj) != 3 or "x" not in obj
            or "y" not in obj or "yaw" not in obj):
        fields(obj, "x", "y", "yaw")
    x, y, yaw = obj["x"], obj["y"], obj["yaw"]
    if type(x) is float and type(y) is float and type(yaw) is float:
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(yaw)):
            raise ValueError("invalid_number")
        return x, y, yaw
    return number(x), number(y), number(yaw)


def header_shape(header):
    fields(header, "context", "source", "instance", "sequence", "stamp_ms", "expires_ms", "version")
    context(header["context"])
    text(header["source"], 64)
    text(header["instance"], 256)
    integer(header["sequence"])
    integer(header["stamp_ms"], TIME_MAX, 0)
    integer(header["expires_ms"], TIME_MAX)
    integer(header["version"], (1 << 32) - 1)


def frame_shape(frame):
    """Validate the complete business frame, independently of any encoder."""
    _validate(frame, collect=False)


def frame_columns(frame):
    """Validate before encoding and collect four float64 columns in point order."""
    return _validate(frame, collect=True)


def _validate(frame, *, collect):
    optional = ("stop_view",) if "stop_view" in frame else ()
    fields(frame, "now_ms", "ego", "permission", "trajectory", *optional)
    view = frame.get("stop_view")
    if view is not None:
        fields(view, "header", "grant", "pose", "sample_expires_ms", "profile_sha256")
        header_shape(view["header"])
        integer(view["grant"])
        pose(view["pose"])
        integer(view["sample_expires_ms"], TIME_MAX)
        text(view["profile_sha256"], 64)
        require(not frame["permission"]["move"] and frame["trajectory"] is None,
                "stop_view_cannot_authorize_motion")
    integer(frame["now_ms"], TIME_MAX - TTL_MS, 0)
    ego, permission, traj = (frame[k] for k in ("ego", "permission", "trajectory"))
    fields(ego, "header", "pose", "speed", "measured")
    header_shape(ego["header"])
    pose(ego["pose"])
    number(ego["speed"])
    require(type(ego["measured"]) is bool, "invalid_measured_flag")
    fields(permission, "context", "grant", "phase", "move", "reason")
    context(permission["context"])
    integer(permission["grant"])
    text(permission["phase"], 32)
    text(permission["reason"], empty=True)
    require(type(permission["move"]) is bool, "invalid_authority_flag")
    if traj is not None:
        fields(traj, "header", "grant", "behavior", "reason", "points")
        header_shape(traj["header"])
        integer(traj["grant"])
        text(traj["behavior"], 32)
        text(traj["reason"], empty=True)
        require(isinstance(traj["points"], list) and len(traj["points"]) <= 4096,
                "invalid_point_array")
        if collect:
            xs, ys, yaws, speeds = array("d"), array("d"), array("d"), array("d")
            add_x, add_y, add_yaw, add_speed = xs.append, ys.append, yaws.append, speeds.append
        for point in traj["points"]:
            if (type(point) is not dict or len(point) != 2
                    or "pose" not in point or "speed" not in point):
                fields(point, "pose", "speed")
            x, y, yaw = pose(point["pose"])
            speed = number(point["speed"])
            if collect:
                add_x(x)
                add_y(y)
                add_yaw(yaw)
                add_speed(speed)
        if collect:
            return xs, ys, yaws, speeds


def check_header(header, expected, source, now, previous):
    require(header["context"] == expected, source + "_context_mismatch")
    require(header["version"] == VERSION, source + "_version_mismatch")
    require(header["source"] == source and header["instance"] == expected["task"],
            source + "_source_mismatch")
    require(header["sequence"] > previous, source + "_sequence_not_increasing")
    stamp, expires = header["stamp_ms"], header["expires_ms"]
    require(stamp <= now < expires, source + "_expired_or_future")
    # The synchronous simulator supplies one new measurement per world tick.
    # A one-step LP trajectory is allowed when a binding constraint expires
    # on the next boundary. It is never extended or reused at that boundary.
    lifetimes = (STEP_MS,TTL_MS) if source == "lp" else (TTL_MS,)
    require(stamp == now and expires-stamp in lifetimes,source+"_unmatched_tick_or_ttl")


def fail_safe(reason):
    """Independent simulator boundary action. This never constitutes a C1 receipt."""
    return dict(receipt=None, throttle=0., brake=1., steer=0., target_speed=0., cte=None,
                state="unconfirmed", reason=reason, diagnostics={"origin": "s_boundary"})
