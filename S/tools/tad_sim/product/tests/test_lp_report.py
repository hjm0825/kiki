"""Offline Q16.7 counterexamples. These synthetic traces are never admissions or replay files."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import sys

from product import lp_report as lp


def motion(t, side='avoid_left'):
    ctx = dict(task='a'*32, ego='Ego_001', epoch=7, route=1)
    def header(source):
        return dict(source=source, instance=ctx['task'], context=ctx, sequence=t//50+1,
                    stamp_ms=t, expires_ms=t+100, version=1)
    return dict(context=ctx, case_id='S02-a', control={'receipt':dict(
                header=header('c1'), accepted=True, grant=3)},
                decision=dict(now_ms=t, version=1, elapsed_us={'lp':375},
                              permission=dict(grant=3, context=ctx, reason='route_activated'),
                              trajectory=dict(header=header('lp'), grant=3, behavior=side, reason='route'),
                              product=dict(lp=dict(source_ns=t*1000000, status=2,
                                                   scores=[dict(side='right', selected=False)]))),
                product=dict(lp=dict(instance=ctx['task'], source_ms=t, elapsed_ms=.375, version='P2.0.0')))


def world(t, x=0., d=3.):
    obj = dict(id=10, x=d, y=0., width=2., length=2., yaw=0., kind='static', created_ms=0)
    p = motion(t)
    return dict(sim_ms=t, sdk_ms=t, x=x, y=0., yaw=0., speed=1., yaw_rate=.2, p2=p,
                objects=[obj], world=dict(token=p['context']['task'], epoch=7, ms=t, entities=[obj]),
                clearance=max(0.,d-x-2.))


def sequence():
    rows = []
    for n in range(13):
        t = n*50
        side = {4:'avoid_left',5:'follow',6:'avoid_right',7:'follow'}.get(n,'avoid_left')
        rows.append(dict(ms=t, x=n, y=0, route=1, station=n, lat=n/10.,
                         gaps={1: .2 if n == 12 else 1., 2:.5 if n==6 else 2.},
                         lp=('measured',n+1.), side=lp._side(motion(t,side),t)))
    return rows


class LPReport(TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[5]
        setup = patch.object(sys,'path',[str(root/'算法/P2/P2.0.0/adapters/simulation'),
                                         str(root/'S'),*sys.path])
        setup.start()
        cls.addClassCleanup(setup.stop)

    def setUp(self):
        self.actors = {1:dict(id=1),2:dict(id=2)}
        self.shape = dict(front=1.,rear=1.,left=1.,right=1.)

    def test_three_windows_staggered_middle_and_whole_minimum_outside_windows(self):
        rows = sequence()
        whole = lp._span(rows,self.actors)
        events = lp._events(rows,self.actors,[(50,150),(200,350),(400,500)],'S02')
        self.assertEqual(whole['clearance'],dict(value=.2, ms=600, ids=[1]))
        self.assertEqual(len(events),3)
        self.assertEqual(events[1]['clearance'],dict(value=.5, ms=300, ids=[2]))
        self.assertEqual(len(events[1]['objects']),2)
        self.assertEqual([e['switches'] for e in events],[0,1,0])
        self.assertEqual(events[1]['changes'][0]['ms'],300)
        self.assertEqual(events[1]['changes'][0]['reason'],'route')
        self.assertEqual(events[1]['changes'][0]['sequence'],7)
        self.assertEqual(events[1]['distance'],3.)
        self.assertEqual(events[1]['detour'],0.)
        self.assertEqual(events[1]['lat_acc'],dict(ms=350,value=.7))

    def test_invalid_ranges_and_partial_recovery(self):
        rows = sequence()
        for intervals in ([(0,50),(50,100)],[(1,50)],[(0,650)],[(50,0)],[(0,None),(150,200)]):
            with self.subTest(intervals=intervals),self.assertRaises(ValueError):
                lp._events(rows,self.actors,intervals,'S02')
        partial, = lp._events(rows,self.actors,[(200,None)],'S02')
        self.assertEqual(partial['last_ms'],600)
        self.assertEqual(partial['clearance']['ms'],600)
        for key in ('returned_ms','distance','detour','reference','switches'):
            self.assertIsNone(partial[key])

    def test_wrong_receipt_does_not_mean_zero_switches(self):
        for edit in ('refusal','grant','stamp','source','permit'):
            p = motion(300,'avoid_right')
            d = p['decision']
            if edit=='refusal': p['control']['receipt']['accepted']=False
            if edit=='grant': d['trajectory']['grant']=99
            if edit=='stamp': d['trajectory']['header']['stamp_ms']=250
            if edit=='source': d['trajectory']['header']['source']='trial'
            if edit=='permit': d['permission']['grant']=9
            rows=sequence()
            rows[6]['side']=lp._side(p,300)
            event,=lp._events(rows,self.actors,[(200,350)],'S02')
            with self.subTest(edit=edit):
                self.assertIsNone(event['switches'])
                self.assertEqual(event['changes'],[])
                self.assertEqual(event['missing_receipt_ms'],300)

    def test_no_route_progress_cannot_borrow_static_straight_lane_for_other_cases(self):
        rows=sequence()
        rows[2]['station']=None
        event,=lp._events(rows,self.actors,[(50,150)],'S08')
        self.assertEqual(event['distance'],2)
        self.assertIsNone(event['detour'])

    def test_ties_missing_and_collisions(self):
        rows=sequence()
        rows[1]['gaps']={1:0.,2:0.}
        rows[4]['lat']=None
        whole=lp._span(rows,self.actors)
        self.assertEqual(whole['clearance'],dict(ms=50,value=0.,ids=[1,2]))
        self.assertIsNone(whole['lat_acc'])
        self.assertEqual(lp._gaps(world(0,d=2.),self.shape),{10:0.})
        for r in rows: r['gaps']={}
        self.assertIsNone(lp._span(rows,{})['clearance'])

    def test_geometry_and_cut_frame_rejection(self):
        self.assertEqual(lp._gaps(world(0),self.shape),{10:1.})
        frame=world(0)
        frame['objects'][0]['analytic_wall']={'kind':'polygon','points':[[2,-1],[4,-1],[4,1],[2,1]]}
        self.assertEqual(lp._gaps(frame,self.shape),{10:1.})
        for edit in ('id','gap','time','world','ego','case','last','cut'):
            frames=[world(0),world(50)]
            m=dict(p2_context=deepcopy(frames[0]['p2']['context']), frame_count=2,last_ms=50)
            if edit=='id':frames[1]['objects']*=2
            if edit=='gap':frames[1]['clearance']=.2
            if edit=='time':frames[1]['sim_ms']=0
            if edit=='world':frames[1]['world']['ms']=0
            if edit=='ego':frames[1]['p2']['context']['ego']='other'
            if edit=='case':frames[1]['p2']['case_id']='other'
            if edit=='last':m['last_ms']=0
            if edit=='cut':frames.pop()
            run=SimpleNamespace(manifest=m,frames=lambda _:iter(frames),run_id='a'*32)
            meta=dict(ego='Ego_001',case_id='S02-a',variant='S02')
            with self.subTest(edit=edit),self.assertRaises(ValueError):
                lp._samples(run,self.shape,meta)

    def test_lp_clock_keeps_missing_and_no_output_timeout(self):
        rows=sequence()
        p=motion(0)
        self.assertEqual(lp._lp(p,0),('measured',.375))
        p['product']['lp']['elapsed_ms']=.1
        self.assertEqual(lp._lp(p,0),('missing',None))
        p['decision']['product']['lp']['status']=4
        p['decision']['trajectory']=None
        p['decision']['elapsed_us']={}
        rows[0]['lp']=lp._lp(p,0)
        rows[1]['lp']=('missing',None)
        rows[2]['lp']=('skipped',None)
        result=lp._timing(rows)
        self.assertEqual(result['timeout'],[0])
        self.assertEqual(result['missing'],[50])
        self.assertEqual(result['skipped'],[100])
        self.assertEqual(result['samples'],10)
        for key in ('p95','p99','max'):self.assertEqual(result[key],dict(value=13.,ms=600))

    def test_reject_changed_verdict_basis_and_unknown_directory(self):
        rows=sequence()
        whole=lp._span(rows,self.actors)
        metrics=dict(clearance=dict(value=.2,ms=600,samples=13),lat_acc={},switches={},detour={})
        lp._check_metrics(metrics,whole,[])
        for key,value in (('ms',550),('samples',12),('value',1.)):
            altered=deepcopy(metrics)
            altered['clearance'][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):
                lp._check_metrics(altered,whole,[])
        for cat in (None,SimpleNamespace(freeze={'acceptance':False}),SimpleNamespace(freeze={'acceptance':True})):
            with self.assertRaises(ValueError):
                lp.read_report(cat,'a'*32)
        with self.assertRaises(ValueError):
            lp.read_report(SimpleNamespace(freeze={'acceptance':True}),'invalid')
