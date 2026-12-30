"""Offline pose fixtures through P2's actual case, S owner, receiver and sensor classes."""
from collections import Counter
from copy import deepcopy
from math import cos, sin
import unittest

from adapter import editable_world as world
from adapter.observation import Sensor
from formal_narrow import ORIGIN
from formal_narrow_block import CheckClock
from p2_product.plant import State
from p2_product.scenarios import SPEC
from . import Trigger, compile_case, verify
from .narrow_motion import VERSION

X,Y=ORIGIN
SHAPE=SPEC['envelope_m']
CORES=(1516,1576,1762,1786,1789)


def fixture(slot):
    case=compile_case(slot)
    return case,Trigger(case,'d'*32,1,SHAPE)


def advance_to_line(case,trigger,channels=None,speed=1.):
    """A measured front corner crosses even while the parallel projection is short."""
    p=case['condition']['params']
    yaw=.05
    s=50.
    if case['clause'] in ('Q21.9','Q21.11','Q21.12'):
        line=60.-p['pedestrian']['front_gap_m'] if p.get('pedestrian') else 40.
        s=line-SHAPE['front']*cos(yaw)-SHAPE['right']*sin(yaw)
        assert s+.001+SHAPE['front']<line
    before=State(X+s-.001,Y,yaw,speed)
    after=State(X+s+.001,Y,yaw,speed)
    first=trigger.step(0,State(*case['positions']['start']['pose'],0.))
    trigger.step(50,before)
    assert trigger.report()['untriggered']==['formal_obstacle']
    event=trigger.step(100,after,channels=channels)
    return first,event,after


class MotionTest(unittest.TestCase):
    def test_extension_matrix_and_independent_owner_receiver(self):
        counts=Counter()
        for slots in (range(1507,1555,3),range(1567,1684,3),range(1750,1804,3)):
            for slot in slots:
                with self.subTest(slot=slot):
                    if slot in CORES:
                        c=compile_case(slot)
                        self.assertEqual((c['source'],c['layer']),('S-Q28-R1','核心'))
                        self.assertEqual(c['program']['formal_obstacle']['version'],'Q28-R1-S03-1')
                        continue
                    c,t=fixture(slot)
                    q=c['clause']
                    p=c['condition']['params']
                    counts[q]+=1
                    self.assertTrue(c['supported'])
                    self.assertEqual((c['source'],c['layer']),('P2-Q28-R1','扩展'))
                    self.assertFalse(p['preset_narrow'])
                    self.assertFalse(c['draft'] or c['program']['events'] or c['external_ops'])
                    self.assertEqual(c['program']['formal_obstacle']['version'],VERSION)
                    self.assertIsNot(t.owner.obstacle_trigger,t.receiver.obstacle_trigger)
                    for rep in (2,3):
                        another=compile_case(slot+rep-1)
                        self.assertEqual((another['cid'],another['rep'],another['program']),
                                         (c['cid'],rep,c['program']))
                        self.assertNotEqual(c['case_sha256'],another['case_sha256'])
                    channel=Sensor(c['sensor']).apply if q=='Q21.15' else None
                    first,event,state=advance_to_line(c,t,{'perception':channel})
                    self.assertEqual(t.report()['trigger_ms'],100)
                    self.assertFalse(t.report()['errors'] or t.report()['untriggered'])
                    reply,=event['results']
                    self.assertEqual((reply['origin'],reply['effective_ms']),('formal',100))
                    actor=event['entities'][-1]
                    if q=='Q21.9':
                        self.assertEqual((actor['kind'],actor['x'],actor['speed']),('pedestrian',X+60,1.5))
                        self.assertEqual(len(first['entities']),5)
                        self.assertEqual(actor['y'],Y+p['pedestrian']['offset_m'][0])
                    elif q in ('Q21.11','Q21.12'):
                        self.assertEqual((actor['kind'],actor['speed']),('vehicle',p['other_mps']))
                        self.assertEqual(actor['width'],SPEC['dimensions']['width_m'])
                        self.assertAlmostEqual(min(x for x,y in world.box(actor))-X,80.)
                        self.assertAlmostEqual(Y+p['width_m']/2-max(y for x,y in world.box(actor)),.2)
                    elif q=='Q21.15':
                        self.assertEqual(reply['command']['frames'],p['drop_frames'])
                        self.assertEqual(first['entities'],event['entities'])
                    else:
                        self.assertEqual(actor['kind'],'static')
                        self.assertEqual((actor['length'],actor['width'],actor['y']),(2,1.8,Y))
                        near=min((x-state.x)*cos(state.yaw)+(y-state.y)*sin(state.yaw)
                                 for x,y in world.box(actor))
                        self.assertAlmostEqual(near-SHAPE['front'],p['block']['front_gap_m'])
                        for gap in event['formal_obstacle']['placement']['wall_gaps_m']:
                            self.assertAlmostEqual(gap,.1)
        self.assertEqual(counts,{'Q21.9':15,'Q21.11':12,'Q21.12':26,'Q21.15':9,'Q21.16':6})

    def test_both_directions_center_wait_and_continuous_crossing(self):
        for slot in (1507,1510,1531,1534):
            with self.subTest(slot=slot):
                c,t=fixture(slot)
                p=c['condition']['params']['pedestrian']
                _,start,pose=advance_to_line(c,t)
                sensor=Sensor(c['sensor'])
                ident=start['entities'][-1]['id']
                old,log=sensor.step(100,pose,start['entities'])
                self.assertNotIn(ident,log['capture']['ids'])
                events=[]
                for ms in range(150,7901,50):
                    frame=t.step(ms,pose)
                    events.extend((ms,r['event']) for r in frame['results'])
                    if ms==1450:
                        _,log=sensor.step(ms,pose,frame['entities'])
                        self.assertIn(ident,log['capture']['ids'])
                    if p['center_hold_s'] and 1450<=ms<6450:
                        actor=frame['entities'][-1]
                        self.assertEqual((actor['y'],actor['speed']),(Y,0.))
                self.assertEqual(events,[(6450,'s03_resume')] if p['center_hold_s'] else [])
                self.assertEqual(frame['entities'][-1]['y'],Y+p['offset_m'][1])
                self.assertEqual(frame['formal_obstacle']['finished_ms'],7800 if events else 2800)
                self.assertEqual(t.report()['trigger_ms'],100)

    def test_script_guard_distinguishes_side_by_side(self):
        for slot,offset,stop in ((1645,0.,True),(1681,-1.,False)):
            with self.subTest(slot=slot):
                c,t=fixture(slot)
                advance_to_line(c,t)
                state=State(X+79.8-SHAPE['front'],Y+offset,0.,1.5)
                frame=t.step(150,state)
                self.assertFalse(frame['ego_contacts'])
                self.assertEqual(frame['formal_obstacle']['script_stop_ms'],150 if stop else None)
                self.assertEqual(frame['entities'][-1]['speed'],0. if stop else 1.5)
                self.assertEqual([x['event'] for x in frame['results']],
                                 ['s03_collision_stop'] if stop else [])
                self.assertEqual(t.report()['trigger_ms'],100)

    def test_wall_loss_only_affects_requested_side_and_recovers(self):
        for slot in range(1750,1780,3):
            if slot in CORES:continue
            with self.subTest(slot=slot):
                c,t=fixture(slot)
                p=c['condition']['params']
                sign=1 if p['side']=='左' else -1
                sensor=Sensor(c['sensor'])
                packets=[]
                end=100+50*p['drop_frames']
                for ms in range(0,end+1,50):
                    state=State(X+(10. if not ms else 49.99 if ms==50 else 50.),Y,0.,0.)
                    f=t.step(ms,state,channels={'perception':sensor.apply})
                    sample,log=sensor.step(ms,state,f['entities'])
                    if not ms:continue
                    self.assertEqual(sample.ms,ms)
                    self.assertEqual(len(f['entities']),2)
                    target,=[x['id'] for x in f['entities'] if sign*(x['y']-Y)>0]
                    missed=100<=ms<end
                    self.assertEqual(log['capture']['missed'],[target] if missed else [])
                    self.assertEqual(len(sample.objects),1 if missed else 2)
                    self.assertEqual(any(sign*y>0 for x,y,z in sample.cloud),not missed)
                    self.assertTrue(any(sign*y<0 for x,y,z in sample.cloud))
                    middle=len(sample.grid)//2
                    other,side=sample.grid[:middle],sample.grid[middle:]
                    if sign<0:other,side=side,other
                    self.assertIn(100,other)
                    self.assertEqual(100 in side,not missed)
                    if missed:self.assertIn(255,side)
                    packets.extend(f['results'])
                self.assertEqual(len(packets),1)
                self.assertEqual(packets[0]['command']['target_id'],target)
                self.assertEqual(t.report()['trigger_ms'],100)

    def test_clearance_clock_resets_on_signed_excess_and_preserves_contacts(self):
        for slot in (1780,1783):
            with self.subTest(slot=slot):
                c,t=fixture(slot)
                _,initial,_=advance_to_line(c,t,speed=.05)
                check=CheckClock()
                for ms in (0,50,100):
                    check.observe(ms,.05,ms==100,False,slot==1783)
                # Excess at the very last tick must invalidate the entire first hold.
                end=12150
                for ms in range(150,end+1,50):
                    speed=-.050001 if ms==6100 else -.05
                    x=initial['entities'][-1]['x'] if ms==end else X+50.
                    frame=t.step(ms,State(x,Y,0.,speed))
                    removed=any(r['command']['op']=='remove' for r in frame['results'])
                    check.observe(ms,speed,False,removed,slot==1783)
                    proof=frame['formal_obstacle']
                    self.assertEqual((proof['confirmed_ms'],proof['clear_ms']),
                                     (check.confirmed,check.removed))
                self.assertEqual(proof['resets'],1)
                self.assertEqual(proof['confirmed_ms'],7150)
                self.assertEqual(proof['clear_ms'],end if slot==1783 else None)
                self.assertEqual(len(frame['entities']),2 if slot==1783 else 3)
                self.assertEqual(frame['ego_contacts'][0]['id'],initial['entities'][-1]['id'])
                if slot==1783:self.assertEqual(frame['results'][0]['target_created_ms'],100)

    def test_missing_channels_and_packet_tampering_cannot_pass(self):
        c,t=fixture(1750)
        _,f,_=advance_to_line(c,t)
        self.assertIsNone(f['results'][0]['effective_ms'])
        self.assertTrue(t.report()['errors'])
        changes=[
            lambda f:f['results'].clear(),
            lambda f:f['results'][0].update(target_created_ms=50),
            lambda f:f['results'][0]['command'].update(speed=.5),
            lambda f:f['results'][0].update(effective_ms=50),
            lambda f:f['formal_obstacle'].update(fired_ms=None),
            lambda f:f['entities'].pop(),
            lambda f:f['entities'][-1].update(created_ms=50),
        ]
        for index,change in enumerate(changes):
            with self.subTest(index=index):
                c,t=fixture(1507)
                step=t.owner.step
                def tampered(ms,*args,**kw):
                    packet=step(ms,*args,**kw)
                    if ms==100:change(packet)
                    return packet
                t.owner.step=tampered
                with self.assertRaises((ValueError,RuntimeError)):advance_to_line(c,t)
                self.assertEqual(t.report()['interruption']['ms'],100)
                self.assertIsNone(t.report()['trigger_ms'])
        c,t=fixture(1783)
        invalid=deepcopy(c)
        invalid['condition']['params']['clear']['wait_s']=4
        with self.assertRaises(ValueError):verify(invalid)
        t.step(0,State(*c['positions']['start']['pose'],0.))
        with self.assertRaises(ValueError):t.step(100,State(X+50,Y,0.,0.))


if __name__=='__main__':
    unittest.main()
