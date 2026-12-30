"""Preserve native identity and geometric accuracy on both orientations and all Q21 radii."""
from copy import deepcopy
from math import cos, hypot, pi
import unittest

from product.wall_view import ProductMap


class LocalMap:
    def points(self, values):
        return list(values)

    def frame(self, sample):
        return dict(ego=sample.get("ego"), objects=[dict(x) for x in (sample.get("frame") or {}).get("objects", [])])


def sample(r, w, side, sign):
    inner = (side == "left") == (sign == 1)
    pair = [r-3., r-w/2.] if inner else [r+w/2., r+3.]
    wall = dict(id=1, kind="sector", start=[190., 370., 0.], side=side, sign=sign, height_m=1.,
                width_m=w, radius_m=r, radii_m=pair)
    return dict(ego="Ego_001", frame=dict(objects=[
        dict(id=10, kind="static", height=1., analytic_wall=wall),
        dict(id=11, kind="static", height=1., x=200., y=370.)]))


class TestWallView(unittest.TestCase):
    def test_faces_and_radial_tolerance(self):
        view = ProductMap(LocalMap())
        for r in (4., 6., 8., 10., 15., 20.):
            for w in (1.6, 1.8, 2., 2.2, 2.4):
                for side in ("left", "right"):
                    for sign in (-1, 1):
                        value = sample(r, w, side, sign)
                        original = deepcopy(value)
                        out = view.frame(value)
                        self.assertEqual(value, original)
                        self.assertEqual(out["ego"], "Ego_001")
                        a, b = out["objects"]
                        self.assertEqual(a["id"], 10)
                        self.assertEqual(b, value["frame"]["objects"][1])
                        wall = a["analytic_wall"]
                        self.assertEqual(wall, value["frame"]["objects"][0]["analytic_wall"])
                        lo, hi = wall["radii_m"]
                        if hi <= 11.:
                            self.assertNotIn("wall_faces", a)
                            continue
                        self.assertEqual(len(a["wall_faces"]), 384)
                        self.assertLess(hi*(1-cos(pi/(4*384))), .0001)
                        def radius(point):
                            return hypot(point[0]-190., point[1]-(370.+sign*r))
                        for j, face in enumerate(a["wall_faces"]):
                            left, right, outer, inner = face if sign > 0 else face[::-1]
                            for pt, target in ((left,lo), (inner,lo), (right,hi), (outer,hi)):
                                self.assertAlmostEqual(radius(pt), target, places=9)
                            for p, q, target in ((left,inner,lo), (right,outer,hi)):
                                mid = [(x+y)/2. for x,y in zip(p,q)]
                                self.assertLess(abs(radius(mid)-target), .0001)
                            if j:
                                prior = a["wall_faces"][j-1]
                                self.assertEqual(set(face) & set(prior), {left, right})

    def test_invalid_metadata(self):
        v = ProductMap(LocalMap())
        for change in [dict(side="right"), dict(sign=0), dict(width_m=2.3), dict(radii_m=[10., 14.]),
                       dict(start=[0., 0., None]), dict(radius_m=40.)]:
            p = sample(15., 2., "left", -1)
            p["frame"]["objects"][0]["analytic_wall"].update(change)
            with self.assertRaises(ValueError):
                v.frame(p)
        self.assertEqual(v.frame(dict(frame=None)), dict(objects=[], ego=None))
