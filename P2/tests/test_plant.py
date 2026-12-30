"""仓库根目录执行 S/venv/bin/python -B P2/tests/test_plant.py。仅读实图，在内存中测试。"""

from copy import deepcopy
import math
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'S/maps'), str(ROOT / 'S'), str(ROOT / 'S/tools/tad_sim')]

from adapter.editable_world import ego_box
from business_map import parse
from first_cases import left_geometry
from pilot_yard import generate
from site_map import files
from P2.adapters.simulation.plant import State, World, advance, road_margin, road_margins, validate_road
from P2.adapters.simulation.scenarios import NAMES, SPEC, STEP, scenario

SHAPE = SPEC['envelope_m']
HOLD = dict(brake=1., throttle=0., steer=0.)


class RoadTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = generate()
        manifest, content = files(source)
        cls.site = SimpleNamespace(bundle=SimpleNamespace(identity=manifest['bundle_id']),
                                   source=source, manifest=manifest, audit=parse(content['audit.json']))
        cls.cases = {k: scenario(cls.site, k) for k in NAMES}

    def test_real_geometry_and_authorization(self):
        audit = deepcopy(self.site.audit)
        left_geometry(self.site)
        for case in self.cases.values():
            validate_road(case)
        self.assertEqual(self.site.audit, audit)
        refs = self.site.source.references
        self.assertEqual(refs['north']['points'], [[230.,330.,0.], [392.,330.,0.]])
        self.assertEqual(refs['east_in']['points'], [[410.,312.,0.], [410.,265.,0.]])
        for name in ('north', 'bend_0', 'east_in'):
            self.assertEqual(refs[name]['width']['stations'], [[0.,1.5,1.5], [1.,1.5,1.5]])
            self.assertEqual(refs[name]['direction'], 108)
            self.assertEqual(refs[name]['permissions']['reverse']['code'], 0)
            self.assertEqual(refs[name]['permissions']['forward'],
                             dict(code=3, borrow_left=False, borrow_right=False,
                                  cross_left=False, cross_right=False))
        # 四分圆三次贝塞尔的径向误差极值在 (3±√3)/6。直接用原控制点核对。
        pts = refs['bend_0']['points']
        k = 24.*(math.sqrt(2.)-1.)
        self.assertEqual(pts, [[392.,330.,0.], [392.+k,330.,0.], [410.,312.+k,0.], [410.,312.,0.]])
        for t in ((3.-math.sqrt(3.))/6., (3.+math.sqrt(3.))/6.):
            weights = [(1-t)**3, 3*t*(1-t)**2, 3*t*t*(1-t), t**3]
            xy = [sum(w*p[i] for w,p in zip(weights,pts)) for i in (0,1)]
            self.assertLess(abs(math.dist(xy,(392.,312.))-18.), .005)
            self.assertAlmostEqual(road_margin('M02',*xy), 1.495-abs(math.dist(xy,(392.,312.))-18.))

    def test_invalid_geometry_is_not_certified_by_endpoints(self):
        for key, index, change in [('M01', 0, dict(left=4.6)), ('M03', 0, dict(borrow_left=False)),
                                   ('M02', 1, dict(borrow_right=True)), ('M02', 1, dict(closed=True))]:
            case = deepcopy(self.cases[key])
            case['graph']['edges'][index].update(change)
            with self.subTest(case=key, change=change), self.assertRaises(ValueError):
                validate_road(case)
        case = deepcopy(self.cases['M02'])
        pts = case['graph']['edges'][1]['center']
        del pts[1:-1]  # 两端符合圆，但长弦内部大幅偏离。
        with self.assertRaises(ValueError):
            validate_road(case)

    def test_straight_extent_and_asymmetric_lane(self):
        for key in set(NAMES)-{'M02'}:
            self.assertEqual(road_margin(key, 140., 330.), 1.5)
            for xy in [(130.,330.), (230.,330.), (180.,328.5), (180.,334.5)]:
                self.assertEqual(road_margin(key,*xy), 0.)
            for xy in [(129.99,330.), (230.01,330.), (180.,328.49), (180.,334.51)]:
                self.assertLess(road_margin(key,*xy), 0.)
        for xy in [(229.99,330.), (410.,264.99), (380.,331.51), (411.51,300.)]:
            self.assertLess(road_margin('M02',*xy), 0.)
        for xy in [(380.,330.), (410.,300.)]:
            self.assertAlmostEqual(road_margin('M02',*xy), 1.5)
        for xy in [(math.nan,330.), (180.,math.inf)]:
            with self.assertRaises(ValueError):
                road_margin('M01',*xy)

    def test_inside_corner_missed_by_four_vertices(self):
        # 真实 T100 右侧中点越内边 20 mm，四个角却都在路内。
        u = math.sqrt(.5)
        offset = (SHAPE['front']-SHAPE['rear'])/2.
        radius = 16.48+SHAPE['right']
        s = State(392.+u*(radius-offset), 312.+u*(radius+offset), -math.pi/4., 0.)
        body = ego_box(s, SHAPE)
        self.assertGreater(min(road_margin('M02',*p) for p in body), 0.)
        for order in (body, body[1:]+body[:1], body[::-1]):
            self.assertAlmostEqual(road_margins('M02',order)[0], -.025)
        frame, _ = World(self.cases['M02'], (s.x,s.y,s.yaw)).step(0,HOLD,[])
        self.assertAlmostEqual(frame['road_margin'], -.025)
        self.assertEqual(frame['road_margin'],frame['swept_road_lower_m'])
        self.assertFalse(frame['collision'])

    def test_swept_bound_across_both_arc_seams(self):
        for x,y in [(391.99,330.), (410.,311.99)]:
            current, swept = road_margins('M02', [(x,y)], .03)
            self.assertEqual(current, 1.5)
            self.assertAlmostEqual(swept, 1.5-.03-.005)
        body = ego_box(State(180.,330.,0.,0.),SHAPE)
        current, swept = road_margins('M01',body,.05)
        self.assertAlmostEqual(current, 1.5-SHAPE['right'])
        self.assertAlmostEqual(swept, current-.05)

    def test_contact_separate_from_boundary(self):
        frame, _ = World(self.cases['M05'], (180.,330.,0.)).step(0,HOLD,[])
        self.assertTrue(frame['collision'])
        self.assertEqual(frame['clearance'], 0.)
        self.assertGreater(frame['road_margin'], 0.)
        frame, _ = World(self.cases['M01'], (229.,330.,0.)).step(0,HOLD,[])
        self.assertLess(frame['road_margin'], 0.)
        self.assertFalse(frame['collision'])


class DynamicsTest(unittest.TestCase):
    def test_speed_saturation_stop_priority_and_coasting(self):
        self.assertEqual(STEP, 50)
        for speed, throttle, brake, v, distance in [
            (2.94,1.,0.,3.,.1494), (.03,1.,1.,0.,.00015), (.9,0.,0.,.8925,.0448125),
            (0.,1.,0.,.15,.00375), (0.,0.,1.,0.,0.),
        ]:
            with self.subTest(speed=speed, throttle=throttle, brake=brake):
                cmd = dict(steer=0., throttle=throttle, brake=brake)
                s, rate, accel, deg = advance(State(0.,0.,0.,speed),cmd,STEP/1000.)
                self.assertAlmostEqual(s.x,distance)
                self.assertAlmostEqual(s.speed,v)
                self.assertAlmostEqual(accel,(v-speed)/.05)
                self.assertEqual((s.y,s.yaw,rate,deg),(0.,0.,0.,0.))

    def test_steering_sign_and_exact_circle(self):
        for steer in (1., -1.):
            k = -steer*math.tan(math.radians(25.))/SPEC['dimensions']['wheelbase_m']
            cmd = dict(steer=steer, throttle=1., brake=0.)
            s, rate, accel, deg = advance(State(0.,0.,0.,3.),cmd,.05)
            self.assertAlmostEqual(s.x,math.sin(.15*k)/k)
            self.assertAlmostEqual(s.y,(1.-math.cos(.15*k))/k)
            self.assertAlmostEqual(s.yaw,.15*k)
            self.assertAlmostEqual(rate,3.*k)
            self.assertEqual((accel,deg),(0.,steer*25.))


if __name__ == '__main__':
    unittest.main()
