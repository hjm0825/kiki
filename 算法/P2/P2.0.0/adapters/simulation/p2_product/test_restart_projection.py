"""Projection-only fixtures. Use the original S world, never an execution receipt."""
from copy import deepcopy
import math
import unittest

from adapter.editable_world import ego_box
from p2_product.cases import Trigger, compile_case
from p2_product.plant import State
from p2_product.restart_bound import bound, selected
from p2_product.restart_projection import audit
from p2_product.scenarios import SPEC, context, digest, header

PHASES = ('车身首次跨越分界线','主车头与前车尾平齐','两车头平齐','主车尾与前车头平齐且尚未回归')
SHAPE = SPEC['envelope_m']


def crossing(i):
    # Four geometric phase fixtures, no planner or controller. At i == 100
    # the ego nose and the stationary vehicle's rear are exactly aligned.
    d = i*.05
    u = min(1., d/4.5)
    yaw = math.atan(4*u*(1-u))
    return State(160.+d,400.+3.*u*u*(3.-2.*u),yaw,1./math.cos(yaw) if i else 0.)


def resting(i):
    return State(160.,400.,0.,0.)


def fixture(n, pose):
    c = compile_case(n)
    token = f'{n:032x}'
    ctx = context(token,c,'7'*64)
    world = Trigger(c,token,ctx['epoch'],SHAPE)
    rows = []
    for i in range(1801):
        ms, s = i*50, pose(i)
        w = world.step(ms,s,dispatch_ms=0)
        # An explicit test input copied from this pose, never a planner reply.
        sample = dict(header=header(ctx,'vehicle',ms,i+1), measured=True,
                      pose=dict(x=s.x,y=s.y,yaw=s.yaw),speed=s.speed)
        p = dict(context=ctx,case_id=c['case_id'],input=dict(now_ms=ms,ego=sample))
        rows.append(dict(**vars(s),world=w,sim_ms=ms,sdk_ms=ms+700,task_start_ms=0,
                         objects=deepcopy(w['entities']),p2=p))
    return c,rows,world.report()


class RestartProjection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.at_zero = fixture(2281,crossing)
        cls.stationary = fixture(2284,resting)

    def test_all_eight_frozen_groups(self):
        for n in range(2278,2302,3):
            with self.subTest(n=n):
                pos = (n-2278)//3 % 4
                c,rows,t = self.at_zero if n == 2281 else fixture(n,crossing)
                a = audit(c,rows,t)
                self.assertEqual(a['leader'],'3221225473')
                self.assertEqual(a['phase'],PHASES[pos])
                self.assertEqual(a['frames'],1801)
                self.assertEqual(a['observed_ms'],90000)
                self.assertEqual(a['ramp_samples'],40)
                self.assertTrue(a['triggered'])
                edge = a['trigger_ms']
                self.assertEqual(edge,(600,5000,7600,10200)[pos])
                self.assertEqual(a['first_line_crossing_ms'],600)
                self.assertEqual(a['first_target_crossing_ms'],edge)
                self.assertEqual(a['projections'][PHASES[pos]]['first_eligible_ms'],edge)
                self.assertEqual(a['lead_restarted_ms'],edge+50)
                self.assertEqual(a['lead_displaced_ms'],edge+100)
                self.assertEqual(a['lead_at_target_ms'],edge+2000)
                self.assertEqual([r['objects'][0]['speed'] for r in rows[edge//50:edge//50+41]],
                                 [k/40 for k in range(41)])

    def test_untriggered_keeps_nulls_and_full_observation(self):
        c,f,t = self.stationary
        a = audit(c,f,t)
        self.assertEqual(a,audit(c,f,None))
        self.assertFalse(a['triggered'])
        self.assertEqual(a['ramp_samples'],0)
        self.assertAlmostEqual(a['max_target_projection_m'],-5.-SPEC['dimensions']['length_m'])
        for k in ('trigger_ms','lead_restarted_ms','lead_displaced_ms','lead_at_target_ms',
                  'first_line_crossing_ms','first_target_crossing_ms'):
            self.assertIsNone(a[k])
        with self.assertRaises(ValueError):
            audit(c,f,dict(t,untriggered=[]),allow_partial=True)

    def test_all_repeats_are_bound_before_geometry(self):
        for slot in range(2278,2302):
            c = compile_case(slot)
            self.assertTrue(bound(c))
            for key,value in (('rep',True),('clause','Q22.14'),('requirements',[]),('program',{}),
                              ('display_id','P0000'),('external_ops',[])):
                bad = dict(c,**{key:value})
                del bad['case_sha256']
                bad['case_sha256'] = digest(bad)
                self.assertTrue(selected(bad))
                with self.subTest(slot=slot,field=key), self.assertRaises(ValueError):
                    bound(bad)
        for outside in (2277,2302,2278.,None):
            self.assertFalse(selected(dict(slot=outside)))

    def test_longitudinal_zero_needs_simultaneous_line_crossing(self):
        # Deliberate geometry-only negative, with no claim about safe motion.
        def original_lane(i):
            return State(160.+min(i,101)*.05,400. if i<=101 else 402.,0.,1. if 0<i<=101 else 0.)
        c,f,t = fixture(2281,original_lane)
        a = audit(c,f,t)
        self.assertEqual(a['first_target_crossing_ms'],5000)
        self.assertEqual(a['first_line_crossing_ms'],5100)
        self.assertIsNone(a['projections'][PHASES[1]]['first_eligible_ms'])
        self.assertIsNone(a['trigger_ms'])
        self.assertIsNone(a['lead_restarted_ms'])

    def test_tangent_is_not_over_the_lane_divider(self):
        def high(yaw):
            return max(y for x,y in ego_box(State(10.,.5,yaw,0.),SHAPE))
        lo, hi = 0., .4
        for _ in range(80):
            mid = (lo+hi)/2
            if high(mid) <= 1.5:
                lo = mid
            else:
                hi = mid
        self.assertEqual(high(lo),1.5)
        self.assertGreater(high(hi),1.5)
        def on_line(i):
            if not i:
                return resting(i)
            return State(160.,400.5,lo if i==1 else hi,0.)
        c,f,t = fixture(2278,on_line)
        self.assertEqual(f[1]['world']['s04']['projected'][PHASES[0]],0.)
        self.assertEqual(audit(c,f,t)['trigger_ms'],100)
        bad = deepcopy(f[1])
        bad['world']['s04']['projected'][PHASES[0]] = 1e-15
        with self.assertRaises(ValueError):
            audit(c,[f[0],bad]+f[2:],t)

    def test_original_local_exact_zero_and_rounding(self):
        c,f,t = self.at_zero
        q = f[100]
        self.assertEqual(q['world']['s04']['projected'][PHASES[1]],0.)
        lead = q['objects'][0]
        self.assertLess(q['x']-150.+SHAPE['front']-(lead['x']-150.-lead['length']/2),0.)
        self.assertEqual(audit(c,f,t)['trigger_ms'],5000)
        for value in (1e-15,-1e-15):
            bad = deepcopy(q)
            bad['world']['s04']['projected'][PHASES[1]] = value
            with self.assertRaises(ValueError):
                audit(c,f[:100]+[bad]+f[101:],t)

    def test_native_initial_coordinates_are_measured_not_snapped(self):
        # Native WGS84 round trip at the same pilot_follow start.
        start = (159.9999999989155,400.0000000002377,0.)
        c,f,t = fixture(2284,lambda i: State(*start,0.))
        a = audit(c,f,t)
        self.assertFalse(a['triggered'])
        self.assertEqual(a['max_line_projection_m'],f[0]['world']['s04']['projected'][PHASES[0]])
        self.assertNotEqual(a['max_line_projection_m'],SHAPE['left']-1.5)
        for k,v in (('x',160.+1.1e-8),('x',160.-1.1e-8),('y',400.+1.1e-8),
                    ('y',400.-1.1e-8),('yaw',1.e-12),('speed',1.e-12)):
            bad = deepcopy(f[0])
            ego = bad['p2']['input']['ego']
            data = ego if k=='speed' else ego['pose']
            bad[k] = data[k] = v
            with self.subTest(k=k,v=v), self.assertRaisesRegex(ValueError,'初始位姿'):
                audit(c,[bad]+f[1:],t)

    def test_coordinated_projection_offset_cannot_advance_trigger(self):
        c,f,t = self.at_zero
        rows = deepcopy(f[:102])+f[102:]
        # Move the actual nose one map ulp short, and forge an equally early
        # rear reference, including on the initial record. Trigger still says 5 s.
        q = rows[100]
        shift = math.ulp(q['x'])
        q['x'] -= shift
        q['p2']['input']['ego']['pose']['x'] = q['x']
        half = SPEC['dimensions']['length_m']/2
        centre = 10.+SHAPE['front']+5.+half
        for r in rows[:102]:
            ego = State(r['x']-150., r['y']-400., r['yaw'], r['speed'])
            xs = [x for x,y in ego_box(ego,SHAPE)]
            world = r['world']['s04']['projected']
            world[PHASES[1]] = max(xs)-(centre-half-shift)
            world[PHASES[2]] = max(xs)-(centre+half)
            world[PHASES[3]] = min(xs)-(centre+half)
        self.assertEqual(q['world']['s04']['projected'][PHASES[1]],0.)
        with self.assertRaises(ValueError):
            audit(c,rows,t)

    def test_raw_prefix_clock_identity_and_motion_damage(self):
        c,f,t = self.at_zero
        for rows in ([],f[1:],f[:-1],f+[f[-1]],f[:20]+[f[19]]+f[21:]):
            with self.assertRaises(ValueError):
                audit(c,rows,None,allow_partial=True)
        for i,k,value in ((0,'speed',False),(1,'id',3221225494),(1,'source_ms',0),(2,'kind','static'),
                          (100,'speed',.025),(101,'x',168.062),(140,'speed',.975),(141,'speed',.9)):
            bad = deepcopy(f[i])
            bad['objects'][0][k] = bad['world']['entities'][0][k] = value
            with self.subTest(ms=i*50,field=k), self.assertRaises(ValueError):
                audit(c,f[:i]+[bad]+f[i+1:],None,allow_partial=True)
        for key,value in (('sdk_ms',999),('task_start_ms',False),('speed',float('nan'))):
            with self.assertRaises(ValueError):
                audit(c,[f[0],dict(f[1],**{key:value})]+f[2:],None)
        with self.assertRaises(ValueError):
            audit(c,f,dict(t,trigger_ms=5050))
        with self.assertRaises(ValueError):
            audit(c,f,t,allow_partial=1)

    def test_late_ramp_is_reportable_only_in_a_complete_window(self):
        for i in (1760,1761,1799,1800):
            c,f,t = fixture(2278,lambda j: State(160.,402.,0.,0.) if j>=i else resting(j))
            a = audit(c,f,t,allow_partial=True)
            self.assertEqual(a['trigger_ms'],i*50)
            self.assertEqual(a['ramp_samples'],1800-i)
            self.assertEqual(a['lead_restarted_ms'],(i+1)*50 if i<1800 else None)
            self.assertEqual(a['lead_displaced_ms'],(i+2)*50 if i<1799 else None)
            self.assertEqual(a['lead_at_target_ms'],90000 if i==1760 else None)
            if i==1760:
                self.assertEqual(a,audit(c,f,t))
            else:
                with self.assertRaisesRegex(ValueError,'未完整实测'):
                    audit(c,f,t)
                with self.assertRaises(ValueError):
                    audit(c,f[:-1],None,allow_partial=True)
