"""Project large Q21 bends with the original 0.1 mm per-face radial-error bound."""
from functools import lru_cache
from math import cos, isfinite, pi

from .contract import ensure


def _finite(x):
    return type(x) in (int, float) and isfinite(x)


def _sector(wall):
    from representative_s03_geometry import arc_for
    sign, side = wall["sign"], wall["side"]
    r, width = wall["radius_m"], wall["width_m"]
    radii, start = wall["radii_m"], wall["start"]
    ensure(type(sign) is int and sign in (-1, 1) and side in ("left", "right")
           and _finite(r) and r in (4., 6., 8., 10., 15., 20.)
           and _finite(width) and width in (1.6, 1.8, 2., 2.2, 2.4)
           and len(radii) == 2 and all(map(_finite, radii))
           and len(start) == 3 and all(map(_finite, start)), "弯道墙参数或入口不完整")
    inner = (side == "left") == (sign > 0)
    expected = [r-3., r-width/2] if inner else [r+width/2, r+3.]
    ensure(radii == expected and wall["height_m"] == 1., "弯道墙半径或高度与实录不符")
    return arc_for(wall)


@lru_cache(maxsize=96)
def _project(view, arc, lo, hi):
    count = 384
    ensure(0. < lo < hi and hi*(1-cos(pi/(4*count))) < .0001, "弯道墙显示弦差达到 0.1 mm")
    def side(r):
        points = [arc.pose(pi/2*(i/count), arc.sign*(arc.radius-r)) for i in range(count+1)]
        projected = view.points([(p.x, p.y) for p in points])
        ensure(len(projected) == count+1 and all(_finite(x) and _finite(y) for x,y in projected),
               "弯道墙原生坐标不完整")
        return projected
    a,b = side(lo),side(hi)
    def face(i):
        part = (a[i],b[i],b[i+1],a[i+1])
        return part if arc.sign > 0 else part[::-1]
    return tuple(face(i) for i in range(count))


class ProductMap:
    """The native engine keeps all ego, route, motion and actor coordinates."""
    def __init__(self, view):
        self._view = view

    def __getattr__(self, key):
        return getattr(self._view, key)

    def frame(self, sample):
        f = sample["frame"]
        if f is None:
            return self._view.frame(sample)
        items = f.get("objects", [])
        large = {}
        for i, obj in enumerate(items):
            wall = obj.get("analytic_wall")
            if not wall or wall.get("kind") != "sector":
                continue
            arc = _sector(wall)
            lo, hi = wall["radii_m"]
            if hi > 11.:
                ensure(wall["height_m"] == obj["height"] and obj["kind"] == "static",
                       "墙面实录身份或高度错误")
                large[i] = _project(self._view, arc, lo, hi)
        if not large:
            return self._view.frame(sample)
        # ReplayMap.frame handles the standard walls and geographic pose for every
        # object. Substitute only the visual mesh in this private drawing packet.
        stripped = [({k: v for k,v in obj.items() if k != "analytic_wall"} if i in large else obj)
                    for i, obj in enumerate(items)]
        out = self._view.frame(dict(sample, frame=dict(f, objects=stripped)))
        ensure(len(out["objects"]) == len(items), "原生对象数量变化")
        for i, faces in large.items():
            record = out["objects"][i]
            ensure(record["id"] == items[i]["id"], "原生墙体标识变化")
            record.update(analytic_wall=items[i]["analytic_wall"], wall_faces=faces)
        return out
