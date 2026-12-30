"""P2 product inputs. Scene truth and future controls never enter planning messages."""
import hashlib
import json
import math
from pathlib import Path

import yaml

import os

ROOT = Path(__file__).resolve().parents[3]
PROJECT = Path(os.environ.get("P2_PROJECT",ROOT.parents[2]))
S = PROJECT / 'S'
STEP = 50
PLANNER = "P2Product_Planning"
CONTROLLER = "C1Product_Control"
SPEC = yaml.safe_load((S/'vehicle/t100.yaml').read_bytes())


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(',',':'),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def vehicle():
    return dict(**SPEC['envelope_m'], wheelbase=SPEC['dimensions']['wheelbase_m'],
                steer_limit_rad=math.radians(SPEC['equivalent_front_steer_limit_deg']),
                max_speed=SPEC['kinematics']['maximum_speed_mps'],
                brake_mps2=SPEC['kinematics']['brake_deceleration_mps2'])


def pose(x, y, yaw):
    return dict(x=float(x), y=float(y), yaw=float(yaw))


def xyz(p):
    return [p[k] for k in ('x','y','yaw')]


def header(c, source, ms, sequence, ttl=100):
    return dict(context=c,source=source,instance=c['task'],sequence=sequence,
                stamp_ms=ms,expires_ms=ms+ttl,version=1)


def context(token, case, build):
    # Bind revisions to the frozen inputs. The full digests stay in the manifest.
    return dict(ego='Ego_001',task=token,epoch=int(token[:13],16) or 1,stage=1,
                map=int(case['bundle_id'][:13],16),scene=int(case['case_sha256'][:13],16),
                vehicle=int(digest(vehicle())[:13],16),route=1,segment=1,
                composition=int(build[:13],16))
