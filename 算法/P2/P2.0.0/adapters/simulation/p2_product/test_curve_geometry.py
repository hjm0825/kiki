"""Offline Q22.7 geometry checks. Only isolated poses, no SDK or control."""
from copy import deepcopy
import json
import math
import unittest

from adapter.editable_world import ego_box
from formal_curve_follow import Route
from representative_dynamic_safety import curve_margin
from representative_s04_world import _local_to_map
from representative_s04_map import axis
from . import curve_geometry as g
from .cases import compile_case, site_model
from .scenarios import digest, SPEC


_SHAPE = SPEC['envelope_m']
_ROUTE = Route(15., -1)
_TOKEN = 'a'*32


def _pose(s, radial=0., yaw_delta=0.):
    p = _ROUTE.pose(s)
    return dict(x=395.+p.x-radial*math.sin(p.yaw),
                y=330.+p.y+radial*math.cos(p.yaw), yaw=p.yaw+yaw_delta)


def _frame(case, ms, ego_s=None):
    # Isolated original S geometry functions. No trigger, controller, or
    # temporal integration. The swept bounds here are unit-test fixtures.
    s = ms/1000.-20.
    if ego_s is None:
        ego_s = s-5.-SPEC['dimensions']['length_m']
    ego, lead = _ROUTE.pose(ego_s), _ROUTE.pose(s)
    obj = _local_to_map(axis(case['condition']), _ROUTE.actor(s, 1., _SHAPE), ms, SPEC)
    truth = _ROUTE.measure(ego, lead, _SHAPE)
    turns = [obj['id']] if _ROUTE.pose(s-.05).yaw != lead.yaw else []
    truth.update(cid=case['cid'], station_m=s, turning=turns, ego_turning=0 < ego_s < _ROUTE.length)
    world = dict(token=_TOKEN, epoch=int(_TOKEN[:13],16), ms=ms, entities=[deepcopy(obj)],
                 script_contacts=[], ego_contacts=[], s04=truth, results=[], events=[],
                 clearances={}, manual_triggers=[], event_overrides={},
                 permits=dict(visits={}, sends=[], replies=[], last_send=None, last_reply=None))
    margin = curve_margin(ego_box(ego, _SHAPE))
    return dict(sim_ms=ms, task_start_ms=0, traffic_changes=[], objects=[obj], world=world,
                speed=1. if ms else 0., **_pose(ego_s), clearance=truth['clearance_m'],
                swept_clearance_lower_m=truth['clearance_m']-(.2 if ms else 0.),
                road_margin=margin, swept_road_lower_m=margin-g.MAP_ERROR_M-(.1 if ms else 0.),
                collision=False, sweep_unknown=False, road_contact=None)


class TestCurveGeometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = compile_case(2020)

    def test_pinned_repetitions_and_json(self):
        for n in (2020, 2021, 2022):
            case = compile_case(n)
            f = _frame(case, 0)
            data = g.geometry(case, f, 0)
            self.assertEqual(json.loads(json.dumps(data, allow_nan=False)), data)
            self.assertEqual(data['leader'], '3221225473')
            self.assertEqual((data['lead_mps'], data['ego_mps']), (1., 0.))
            self.assertAlmostEqual(data['longitudinal_m'], 5.)
            self.assertAlmostEqual(data['clearance_m'], 5.)
            self.assertAlmostEqual(f['objects'][0]['x'], 375.4742802574985)
            self.assertAlmostEqual(f['objects'][0]['y'], 330.00493607442473)
            self.assertAlmostEqual(data['lead_s_m'], -20.)

    def test_wrong_slots_and_rehashed_inputs(self):
        for n in (1981,1996,2014,2017,2023,2032,2056,2067,2092):
            with self.subTest(slot=n), self.assertRaises(ValueError):
                g.bind(compile_case(n))
        for path, value in (
                (('slot',), 2021), (('slot',), 2020.), (('rep',), True),
                (('condition','params','front_mps'), .8), (('timeout_ms',), 90000),
                (('graph','edges',1,'center',1,'x'), 395.), (('map_sha256',), '0'*64),
                (('program','formal_s04','implementation'), '1'*64),
                (('graph','edges',0,'speed_limit'), 1.6), (('sensor','mode'), 'simulated')):
            with self.subTest(path=path), self.assertRaises(ValueError):
                case = deepcopy(self.case)
                entry = case
                for k in path[:-1]:
                    entry = entry[k]
                entry[path[-1]] = value
                case.pop('case_sha256')
                case['case_sha256'] = digest(case)
                g.bind(case)

    def test_core_control_points(self):
        refs = site_model(self.case).references
        self.assertEqual(refs['north']['points'], [[230.,330.,0.], [395.,330.,0.]])
        self.assertEqual(refs['east_bypass']['points'][-1], [410.,155.,0.])
        angle = math.pi/8
        h = 4.*15.*math.tan(angle/4)/3
        for i in range(4):
            ref = refs[f's04_turn_{i}']
            self.assertEqual(ref['geometry'], 'MultiPoint')
            self.assertEqual(len(ref['points']), 4)
            for pt, a, d in zip(ref['points'], (i,i,i+1,i+1), (0.,h,-h,0.)):
                t = a*angle
                self.assertAlmostEqual(pt[0], 395.+15.*math.sin(t)+d*math.cos(t), places=10)
                self.assertAlmostEqual(pt[1], 315.+15.*math.cos(t)-d*math.sin(t), places=10)

    def test_two_independent_phase_clocks(self):
        read = g.bind(self.case)
        for ms, expected in ((19950,'entry'), (20000,'bend'), (20050,'bend'),
                             (43550,'bend'), (43600,'exit'), (43650,'exit'), (150000,'exit')):
            frame = _frame(self.case, ms)
            data = read(frame, ms)
            self.assertEqual(data['lead_phase'], expected, ms)
            self.assertAlmostEqual(data['lead_s_m'], ms/1000.-20., places=10)
            self.assertEqual(frame['world']['s04']['turning'], [3221225473] if 20000<ms<=43600 else [])
        for s, phase in ((-1.e-5,'entry'), (0.,'bend'), (1.e-5,'bend'),
                         (_ROUTE.length-1.e-5,'bend'), (_ROUTE.length,'exit'), (_ROUTE.length+.01,'exit')):
            d = read(_frame(self.case, 60000, s), 60000)
            self.assertEqual(d['ego_phase'], phase)
            self.assertEqual(d['lead_phase'], 'exit')

    def test_two_clearances_on_and_across_seams(self):
        read = g.bind(self.case)
        for ms in (18500, 20000, 20500, 26100, 27500, 28100, 31500, 40100,
                   43000, 43600, 45000, 50200, 51000, 52000, 55000):
            f = _frame(self.case, ms)
            d = read(f, ms)
            for name in ('longitudinal_m', 'clearance_m'):
                self.assertAlmostEqual(d[name], f['world']['s04'][name], places=10)
        f = _frame(self.case, 30000)
        d = read(f, 30000)
        self.assertGreater(abs(d['longitudinal_m']-d['clearance_m']), 1.e-3)
        f['world']['s04']['longitudinal_m'] = f['clearance']
        with self.assertRaises(ValueError):
            read(f, 30000)

    def test_whole_body_matches_independent_road_sections(self):
        from adapter.adapter_core import Pose2D
        for i in range(-30, 151):
            for radial, yaw in ((0.,0.), (.65,.12), (-.71,-.08), (.9,-.23)):
                p = _pose(i*.2, radial, yaw)
                local = Pose2D(p['x']-395., p['y']-330., p['yaw'])
                reference = curve_margin(ego_box(local, _SHAPE))
                self.assertAlmostEqual(g.margin(p), reference, places=10)
                self.assertEqual(g.inside(p), reference >= g.MAP_ERROR_M)

    def test_entry_exit_and_error_reserve(self):
        for s in (-165., _ROUTE.length+160.):
            self.assertFalse(g.inside(_pose(s)))
        for s in (-100., _ROUTE.length+110.):
            for left, sign in (('left',1.), ('right',-1.)):
                edge = 1.5-_SHAPE[left]
                for m, valid in ((2*g.MAP_ERROR_M, True), (.5*g.MAP_ERROR_M, False), (-.001, False)):
                    p = _pose(s, sign*(edge-m))
                    self.assertAlmostEqual(g.margin(p), m)
                    self.assertEqual(g.inside(p), valid)
        for invalid in (None, {}, dict(x=math.inf, y=210., yaw=0.), dict(x=400., y=315., yaw=True)):
            self.assertFalse(g.inside(invalid))

    def test_arc_inner_edge_fails_despite_clear_vertices(self):
        from adapter.adapter_core import Pose2D
        p = _pose(_ROUTE.length/2, -1.5+_SHAPE['right']-.01)
        vertices = ego_box(Pose2D(p['x']-395., p['y']-315., p['yaw']), _SHAPE)
        self.assertTrue(all(13.5 < math.hypot(*v) < 16.5 for v in vertices))
        self.assertAlmostEqual(g.margin(p), -.01)
        self.assertFalse(g.inside(p))

    def test_pose_clock_dimensions_and_actor_identity(self):
        read = g.bind(self.case)
        for k, value in (('x',405.), ('y',326.49), ('yaw', 0.), ('speed', True),
                         ('speed',1.000001), ('source_ms', 29950), ('created_ms', False),
                         ('height', 2.), ('width', 1.4), ('length', 2.6), ('source','P1'),
                         ('id',3221225494), ('script_id', True), ('route',[]), ('x',float('nan'))):
            with self.subTest(k=k, value=value), self.assertRaises(ValueError):
                f = _frame(self.case, 30000)
                f['objects'][0][k] = value
                f['world']['entities'] = deepcopy(f['objects'])
                read(f, 30000)
        for ms in (-50, 5, True, 20000., 150050):
            with self.subTest(ms=ms), self.assertRaises(ValueError):
                read(_frame(self.case, 0), ms)
        f = _frame(self.case, 30000)
        f['world']['entities'][0]['x'] += .01
        with self.assertRaises(ValueError):
            read(f, 30000)

    def test_reject_forged_proof_and_unsafe_margins(self):
        read = g.bind(self.case)
        for table, key, value in (
                ('s04','cid',''), ('s04','turning',[]), ('s04','ego_turning',1),
                ('s04','clearance_m',4.), ('s04','station_m',10.1),
                ('world','token','a'*31), ('world','epoch',2), ('world','ms',30050),
                ('world','events',[{}]), ('world','ego_contacts',[1]), ('world','script_contacts',[1]),
                ('world','manual_triggers',[1]), ('world','permits',{}),
                ('frame','speed',1.50000001), ('frame','road_contact',0), ('frame','road_margin',.3),
                ('frame','collision',0), ('frame','speed',False), ('frame','sweep_unknown',True),
                ('frame','swept_clearance_lower_m',.099999999), ('frame','swept_road_lower_m',-.00000001),
                ('frame','clearance',5.), ('frame','swept_road_lower_m',2.), ('frame','traffic_changes',[{}]),
                ('frame','x',None), ('frame','sim_ms',30000.), ('frame','task_start_ms',1)):
            with self.subTest(table=table, key=key), self.assertRaises(ValueError):
                f = _frame(self.case, 30000)
                target = dict(frame=f,world=f['world'],s04=f['world']['s04'])[table]
                target[key] = value
                read(f, 30000)
        for frame, ms in ((_frame(self.case, 0, -28.), 0), (_frame(self.case, 30000, 16.), 30000),
                          (_frame(self.case, 30000, 9.), 30000), ({}, 0)):
            with self.assertRaises(ValueError):
                read(frame, ms)

    def test_boundary_time_cannot_shift_a_phase(self):
        read = g.bind(self.case)
        f = _frame(self.case, 20000)
        f['objects'][0]['x'] -= 1.e-8
        f['world']['entities'] = deepcopy(f['objects'])
        with self.assertRaises(ValueError):
            read(f, 20000)
        f = _frame(self.case, 20000)
        f['world']['s04']['station_m'] -= 1.e-8
        with self.assertRaises(ValueError):
            read(f, 20000)

    def test_unsupported_channel_and_impossible_sweep(self):
        read = g.bind(self.case)
        f = _frame(self.case, 30000)
        f['world']['extra_source'] = 'alternate'
        with self.assertRaises(ValueError):
            read(f, 30000)
        f = _frame(self.case, 30000)
        f['swept_clearance_lower_m'] = f['clearance']
        with self.assertRaises(ValueError):
            read(f, 30000)
        for key in ('swept_clearance_lower_m', 'swept_road_lower_m'):
            f = _frame(self.case, 0)
            f[key] -= .001
            with self.subTest(key=key), self.assertRaises(ValueError):
                read(f, 0)
