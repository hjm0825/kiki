"""Offline port contract checks. Fixtures do not produce acceptance records."""
import unittest
from copy import deepcopy
from types import SimpleNamespace

from adapter.adapter_core import convex_polygons_distance
from adapter.editable_world import box
from adapter.traffic_permits import wire
from p2_product.scenarios import context,header,SPEC
from p2_product.scene_io import build_scene
from p2_product.verdict_traffic_business import _windows
from .business_bridge import BusinessBridge
from .compiler import compile_case,verify
from .presence import Presence
from .traffic import Warehouse


def make(slot):
    c=compile_case(slot)
    ctx=context('e'*32,c,'f'*64)
    return c,ctx,BusinessBridge(c,ctx)


class TestBusinessBridge(unittest.TestCase):
    def test_global_unscoped(self):
        c,ctx,b=make(3271)
        visit=dict(inside=True,visit=1,zone=23,entered_ms=0,entry='entry1',
                   entry_candidates=['entry1'],stop='A1')
        for ms in [0,50,100]:
            sends=[] if ms else [dict(sent_ms=0,target='A',seq=1,replay_seq=None,
                                       raw=wire(24,0),visit=visit)]
            f=dict(sim_ms=ms,world=dict(permits=dict(visits={'A':visit},sends=sends)))
            scene=dict(signals=[],input_events=[])
            b.prepare(ms,f,scene)
            if ms!=100:
                self.assertEqual(scene['signals'],[])
                self.assertEqual(b.observe(ms,f,scene,{},{}),[])
            else:
                [msg]=scene['signals']
                self.assertEqual((msg['zone'],msg['request'],msg['visit']),('','',0))
                self.assertEqual(f['legacy_input']['raw'],wire(1,100))
                # Scheduling a stimulus is never evidence for LD rejection.
                [ack]=b.observe(ms,f,scene,{}, {})
                self.assertEqual(ack['status'],'unconfirmed')

    def test_distinct_dock_sources(self):
        for slot in (3496,3499,3502,3505):
            c,ctx,b=make(slot)
            for t in (0,50,100,150):
                f=dict(sim_ms=t,x=189. if t<150 else 190.,y=370.,yaw=0.,world={})
                o=dict(header=header(ctx,'perception',t,t//50+1),objects=[],complete=True)
                z=build_scene(c,ctx,t,o,f,{},None)
                original=deepcopy(z['dock_edges'])
                b.prepare(t,f,z)
                if slot==3496 or t==150:
                    self.assertEqual(f['dock_fault']['fault'],c['condition']['params']['distance_fault'])
                    if slot==3502:
                        self.assertEqual(z['dock_edges'],cached)
                        self.assertLessEqual(cached[0]['header']['expires_ms'],150)
                    elif slot==3505:
                        self.assertLess(z['dock'][0]['clearance_m'],0.)
                    else:
                        self.assertEqual(z['dock_edges']+z['dock'],[])
                else:
                    self.assertNotIn('dock_fault',f)
                    if not t:cached=original
                self.assertEqual(b.observe(t,f,z,{},{}),[])

    def test_probe_requires_real_residual(self):
        from formal_native_inputs import frozen_car
        from representative_s04_map import axis
        c=compile_case(3088)
        p=c['condition']['params']
        def feed(w,t,u,d,spent,speed):
            e=dict(stopped=not speed,insufficient=spent,blocked=True,probe_active=not spent,
                   event='one',source_ns=t*1000000,travel_m=u,remaining_m=2-u,
                   motion_reason='creep_limit' if spent else 'verified_creep')
            w.observe(t,SimpleNamespace(x=d,y=0.,yaw=0.,speed=speed),
                      dict(op='occlusion',status='applied',source_ms=t,evidence=e))
        for reported,actual,expected in ((1.89,1.89,None),(1.899,1.8,None),
                                         (1.899,1.899,50),(2.01,2.01,None)):
            w=Warehouse(p,axis(c['condition']),frozen_car())
            feed(w,0,0.,0.,False,.1)
            feed(w,50,reported,actual,True,0.)
            self.assertEqual(w.low,expected)

    def test_physical_probe_event_once(self):
        from formal_native_inputs import frozen_car
        from representative_s04_map import axis
        for n,action in ((3082,'pause'),(3085,'replan'),(3088,'reenter')):
            c=compile_case(n)
            w=Warehouse(c['condition']['params'],axis(c['condition']),frozen_car())
            def feed(t,d):
                proof=dict(event='same-visit',stopped=False,insufficient=False,blocked=True,
                           probe_active=True,travel_m=d,remaining_m=2.-d,
                           source_ns=t*1000000,motion_reason='verified_creep')
                w.observe(t,SimpleNamespace(x=d,y=0.,yaw=0.,speed=.1),
                          dict(op='occlusion',status='applied',source_ms=t,evidence=proof))
            feed(0,0.)
            for i in range(1,103):
                _,packet,_=w.step(i*50,0.,{})
                if i==101:
                    cmd=packet['probe_action']
                    self.assertEqual((cmd['action'],cmd['source_ms']),(action,i*50))
                    self.assertTrue(cmd['id'])
                    self.assertAlmostEqual(packet['probe']['probe_m'],.5)
                else:self.assertNotIn('probe_action',packet)
                feed(i*50,.005*i)

    def test_actual_contour_reentry(self):
        for slot in (3637,3640,3643,3646,3649,3652):
            c=compile_case(slot)
            verify(c)
            actor=Presence(c)
            p=c['condition']['params']
            shape=SPEC['envelope_m']
            base=370.+shape['left']
            occupied=[]
            ids=set()
            for t in range(0,15000,50):
                x=190.+.4*t/1000
                items,proof,_=actor.step(t,SimpleNamespace(x=x,speed=.4),{})
                ids.add(items[0]['id'])
                poly=[(x-shape['rear'],base),(x+shape['front'],base),
                      (x+shape['front'],base+3.),(x-shape['rear'],base+3.)]
                if convex_polygons_distance(poly,box(items[0]))<=1.e-9:occupied.append(t)
            hold=round(1000*p['occupancy_s'])
            self.assertEqual(len(ids),1)
            self.assertEqual(_windows(occupied),[[0,hold],[hold+950,2*hold+950]],slot)


if __name__=='__main__':
    unittest.main()
