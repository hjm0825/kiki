"""Source-pinned bend grids. No vehicle, planner or real-time clock is started."""
from collections import Counter
from copy import deepcopy
from math import pi
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from adapter.editable_world import ego_box
from formal_bend import arcs
from formal_native_inputs import frozen_car
from representative_s03_geometry import ENTRY
from representative_s03_sweep import road_margin

from . import compile_case, Trigger
from .compiler import materialize, reset_geometry, verify
from .curved import margin, program
from .taper import Receiver


class CurvedTests(unittest.TestCase):
    shape = frozen_car()["envelope_m"]
    state = SimpleNamespace(x=160., y=370., yaw=0., speed=0.)

    def test_grid_and_signed_references(self):
        counts, sites = Counter(), set()
        for n in range(994, 1354, 3):
            c = compile_case(n)
            row = c["condition"]
            with self.subTest(slot=n):
                self.assertTrue(c["supported"])
                counts[c["source"]] += 1
                sites.add(c["bundle_id"])
                if c["source"] == "P2-Q28-R1":
                    self.assertEqual(c["program"], program(row))
                packet = Trigger(c, "geometry-only", 4, self.shape).step(0, self.state, dispatch_ms=0)
                pieces = arcs(row, ENTRY)
                self.assertGreater(min(packet["wall_clearance_m"]), 20.)
                self.assertEqual(len(packet["entities"]), 2 * len(pieces))
                self.assertFalse(packet["ego_contacts"])
                measure = margin(row)
                self.assertAlmostEqual(measure([(149.8, 370.), (150., 370.), (150., 370.1)]), -.2)
                for arc in pieces:
                    for i in range(13):
                        for delta in (-3.04, -2., 0., 2., 3.04):
                            p = arc.pose(pi/2*(i/12), delta)
                            triangle = [(p.x, p.y), (p.x+.00001, p.y), (p.x, p.y+.00001)]
                            self.assertAlmostEqual(measure(triangle), 3.-abs(delta), delta=.00003)
                            if c["source"] == "S-Q28-R1":
                                body = ego_box(p, self.shape)
                                self.assertAlmostEqual(measure(body), road_margin(pieces, body), places=9)
        self.assertEqual(counts, {"S-Q28-R1": 2, "P2-Q28-R1": 118})
        self.assertEqual(len(sites), 26)

    def test_joins_and_rejection(self):
        with TemporaryDirectory() as tmp:
            for n in (994, 1174, 1351):
                c = compile_case(n)
                site = materialize(c, Path(tmp))
                self.assertIs(reset_geometry(site, c), site)
                tampered = deepcopy(c)
                tampered["positions"]["goal"]["pose"][0] += .1
                with self.assertRaises(ValueError):
                    verify(tampered)
                packet = Trigger(c, "geometry-only", 4, self.shape).step(0, self.state, dispatch_ms=0)
                for mutate in (lambda p: p["entities"].pop(),
                               lambda p: p["entities"][0]["analytic_wall"].update(sign=0),
                               lambda p: p["entities"][-1]["analytic_wall"]["radii_m"].reverse(),
                               lambda p: p["wall_clearance_m"].pop(),
                               lambda p: p["ego_contacts"].append(p["entities"][0])):
                    wrong = deepcopy(packet)
                    mutate(wrong)
                    with self.assertRaises(ValueError):
                        Receiver(c, "geometry-only", 4, self.shape).accept(
                            0, wrong, [], state=self.state, dispatch_ms=0)
