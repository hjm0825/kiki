"""Resolve the immutable C1 install without loading its legacy ROS node or message packages."""

import hashlib
import json
import re
import os
import math
from pathlib import Path
from types import ModuleType

import yaml

from .contract import number, require

S_ROOT = Path(os.environ.get("P2_PROJECT", Path(__file__).resolve().parents[5])) / "S"
CORE_SHA = "898aa7bbfa2f56510b849031ed92ed7432e4fdc2b4b28f3de124fe7d1442c668"
YAML_SHA = "d22b63f1f8f40f1ec2b656ac75cc5455e7a1667a484ddd32bb7137987eac8ea8"
T100_SHA = "1305ec956a6f51af3725b7817833f71d55985bd5986afc2d86c7bd12c7d2e365"


def _verified(path, expected):
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == expected, path.name + "_digest_mismatch")
    return data


def _source(path, data):
    # Only the installed .py bytes participate in the release fingerprint.
    # Never consume or regenerate .pyc files in the frozen tree.
    module = ModuleType(path.stem)
    module.__file__ = str(path)
    exec(compile(data, str(path), "exec"), module.__dict__)
    return module


def t100():
    profile = yaml.safe_load(_verified(S_ROOT / "vehicle/t100.yaml", T100_SHA))
    require(profile["blueprint_id"] == "kinematic.leador.t100"
            and profile["reference_frame"] == "rear_axle_center", "unsupported_vehicle")
    return dict(profile["envelope_m"], wheelbase=profile["dimensions"]["wheelbase_m"],
                steer_limit_rad=math.radians(profile["equivalent_front_steer_limit_deg"]),
                max_speed=profile["kinematics"]["maximum_speed_mps"],
                brake_mps2=profile["kinematics"]["brake_deceleration_mps2"])


def load(vehicle, *, edited=None):
    expected = t100()
    require(isinstance(vehicle, dict) and vehicle.keys() == expected.keys()
            and all(math.isclose(number(vehicle[k]), v, rel_tol=1e-12, abs_tol=1e-12)
                    for k, v in expected.items()), "t100_geometry_or_limits_mismatch")
    registry = S_ROOT / "tools/tad_sim/release_store.py"
    release_store = _source(registry, registry.read_bytes())
    root = S_ROOT / "runs/tad-sim/modules"
    identity = release_store.identity(release_store.verify(root, "C1_Control"))
    require(identity["frozen"] and identity["role"] == "control"
            and identity["version"] == "C1.0.0", "unverified_c1_release")
    prefix = root / identity["registration"] / "install"
    source = prefix / "local/lib/python3.10/dist-packages/c1_control/tracker_core.py"
    core = _source(source, _verified(source, CORE_SHA))
    config = yaml.safe_load(_verified(prefix / "share/c1_control/config/control.yaml", YAML_SHA))
    params = config["/c1_control"]["ros__parameters"].copy()
    require(params.pop("use_sim_time") is True and params.keys() == vars(core.TrackerConfig()).keys(),
            "unsupported_c1_parameters")
    if edited is not None:
        # Only a prechecked engineering configuration may reach this in-memory instance.
        # Keep the installed release and its parameter fingerprint unchanged.
        require(type(edited) is dict and set(edited) == {"profile_sha256", "parameters"} and
                isinstance(edited["profile_sha256"], str) and
                re.fullmatch("[0-9a-f]{64}", edited["profile_sha256"]), "invalid_engineering_selection")
        requested = edited["parameters"]
        require(type(requested) is dict and requested.get("lookahead_base") in (.5, .6) and
                params["lookahead_base"] == .5 and len(params) == 7 and
                all(type(n) is float and math.isfinite(n) for n in requested.values()) and
                requested == dict(params, lookahead_base=requested["lookahead_base"]),
                "unsupported_engineering_parameters")
        params = requested.copy()
        raw = json.dumps(params, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        identity.update(engineering_edit=dict(profile_sha256=edited["profile_sha256"],
                                              parameters_sha256=hashlib.sha256(raw).hexdigest()))
    tracker = core.Tracker(core.TrackerConfig(**params))
    require(vars(tracker.config) == params, "tracker_configuration_mismatch")
    identity.update(tracker_core_sha256=CORE_SHA, control_yaml_sha256=YAML_SHA,
                    vehicle_yaml_sha256=T100_SHA, effective_parameters=params)
    return core, tracker, identity
